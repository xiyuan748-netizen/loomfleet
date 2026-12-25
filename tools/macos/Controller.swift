import AppKit
import UniformTypeIdentifiers

enum Phase: String {
  case loading, idle, demo, demoDone, starting, connecting, ready, busy, reconnecting
  case stopping, external, failed
}

enum Sheet: String, Identifiable {
  case invitation, agents, doctor
  var id: String { rawValue }
}

final class Controller: ObservableObject {
  @Published var chinese = Locale.preferredLanguages.first?.hasPrefix("zh") ?? false
  @Published var role = "new"
  @Published var version = ""
  @Published var phase = Phase.loading
  @Published var problem = ""
  @Published var demoText = ""
  @Published var sheet: Sheet?
  @Published var invitation: Invitation?
  @Published var inventory: Inventory?
  @Published var diagnostics: Diagnostics?
  @Published var pending = false
  @Published var previous: URL?
  private var inviteContents: Data?
  private var service: Process?
  private var lastMessage = ""
  private var quitting = false

  var ownsService: Bool { service != nil }
  var isHub: Bool { role == "hub" }
  var running: Bool { phase == .external || ownsService }
  var usable: Bool { phase != .loading && phase != .failed && !pending }

  func t(_ en: String, _ zh: String) -> String { chinese ? zh : en }

  func refresh(resume: Bool = false) {
    phase = .loading
    Engine.capture(["identity"]) { result in
      guard let info = result.decode(Identity.self), result.ok else {
        self.phase = .failed
        self.problem = result.text
        return
      }
      self.role = info.role
      self.version = info.version
      self.phase = info.running ? .external : .idle
      if info.role == "new", let previous = Engine.previousProfile() {
        self.previous = previous
        self.role = "upgrade"
      }
      if resume && !info.running {
        if info.role == "hub" { self.startHub() }
        if info.role == "worker" { self.startWorker() }
      }
    }
  }

  func migrate() {
    guard let previous, !pending, phase == .idle else { return }
    pending = true
    Engine.capture(["import-profile", previous.path]) { result in
      self.pending = false
      guard result.ok else {
        self.problem =
          self.t(
            "Close the old app and finish any active tasks before importing. ",
            "请在旧版中完成或取消未结束的任务，然后退出旧程序再导入。") + "\n" + result.text
        return
      }
      self.previous = nil
      self.refresh(resume: true)
    }
  }

  func startHub() {
    role = "hub"
    start(["hub", "--headless"], phase: .starting)
  }

  func startWorker() {
    start(["worker"], phase: .connecting)
  }

  func demo() {
    demoText = ""
    start(["demo", "--burst"], phase: .demo)
  }

  func start(_ args: [String], phase next: Phase, input: Data? = nil) {
    guard service == nil, !pending, phase != .external else { return }
    lastMessage = ""
    problem = ""
    phase = next
    do {
      service = try Engine.observe(
        args, input: input,
        line: { [weak self] line in
          self?.receive(line)
        },
        completed: { [weak self] status in
          self?.ended(status)
        })
    } catch {
      problem = error.localizedDescription
      refresh()
    }
  }

  func receive(_ line: String) {
    if phase == .stopping || line.isEmpty { return }
    if phase == .demo {
      if line.contains("workers verified") || line.contains("verified inventory")
        || line.hasPrefix("PASS")
      {
        demoText = String((demoText + line + "\n").suffix(1600))
      }
    } else if isHub {
      if line.hasPrefix("Loomfleet · worker TLS") && phase == .starting {
        phase = .ready
        panel()
        return
      }
    } else if let e = try? JSONDecoder().decode(WorkerEvent.self, from: Data(line.utf8)) {
      switch e.worker {
      case "connecting": phase = .connecting
      case "reconnecting": phase = .reconnecting
      case "busy":
        role = "worker"
        phase = .busy
      case "ready":
        role = "worker"
        phase = .ready
      default: break
      }
      return
    }
    lastMessage = String(line.prefix(500))
  }

  private func ended(_ status: Int32) {
    service = nil
    if quitting {
      NSApp.reply(toApplicationShouldTerminate: true)
      return
    }
    if phase == .demo && status == 0 {
      phase = .demoDone
    } else {
      if phase != .stopping && status != 0 {
        problem =
          lastMessage.isEmpty
          ? t("The engine stopped. Run a system check.", "进程已停止，请运行本机诊断。")
          : lastMessage
      }
      refresh()
    }
  }

  func stop() {
    guard let service, phase != .stopping else { return }
    let isDemo = phase == .demo
    phase = .stopping
    if service.isRunning {
      if isDemo { service.interrupt() } else { service.terminate() }
    }
  }

  func quit() -> NSApplication.TerminateReply {
    if !ownsService { return .terminateNow }
    quitting = true
    stop()
    return .terminateLater
  }

  func panel() {
    #if QA
      if ProcessInfo.processInfo.environment["LOOM_QA"] == "1" { return }
    #endif
    Engine.capture(["panel"]) { result in
      if !result.ok { self.problem = result.text }
    }
  }

  func selectInvite() {
    let dialog = NSOpenPanel()
    dialog.title = t("Choose an invitation", "选择总控发来的邀请文件")
    dialog.allowedContentTypes = [.json]
    dialog.canChooseDirectories = false
    dialog.allowsMultipleSelection = false
    guard dialog.runModal() == .OK, let url = dialog.url else { return }
    previewInvite(url)
  }

  func previewInvite(_ url: URL) {
    guard url.isFileURL, !pending, !running, phase == .idle,
      ["new", "pending"].contains(role)
    else { return }
    if url.pathExtension.lowercased() == "zip" {
      problem = t(
        "Ask the hub owner to extract the ZIP and send only your .invite.json file.",
        "请让总控机主解压 ZIP，只发给你一份 .invite.json 邀请文件。")
      return
    }
    let properties = try? url.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey])
    guard properties?.isRegularFile == true,
      (properties?.fileSize ?? Int.max) < 65536,
      let contents = try? Data(contentsOf: url), contents.count < 65536
    else {
      problem = t(
        "Choose an original Loomfleet invitation JSON file.",
        "请选用总控生成的原始 JSON 邀请文件。")
      return
    }
    pending = true
    Engine.capture(["inspect-invite", "-"], input: contents) { result in
      self.pending = false
      guard result.ok, let invite = result.decode(Invitation.self) else {
        self.problem = self.t(
          "Invalid or expired invitation. Ask the hub for a new one.", "邀请文件无效或已过期，请从总控重新下载。")
        return
      }
      self.inviteContents = contents
      self.invitation = invite
      self.sheet = .invitation
    }
  }

  func join() {
    guard let inviteContents else { return }
    sheet = nil
    role = "pending"
    start(["join", "-"], phase: .connecting, input: inviteContents)
    clearInvite()
  }

  func clearInvite() {
    self.inviteContents = nil
    invitation = nil
  }

  func doctor() {
    pending = true
    Engine.capture(["doctor"]) { result in
      self.pending = false
      guard let report = result.decode(Diagnostics.self) else {
        self.problem = result.text
        return
      }
      self.diagnostics = report
      self.sheet = .doctor
    }
  }

  func agents() {
    pending = true
    Engine.capture(["agents"]) { result in
      self.pending = false
      guard let current = result.decode(Inventory.self) else {
        self.problem = result.text
        return
      }
      self.inventory = current
      self.sheet = .agents
    }
  }

  func save(_ choices: Inventory, model: String, name: String, cache: Int) {
    var args = ["agents", "--cache-mib", String(cache)]
    args += [choices.delegate_search ? "--delegate-search" : "--no-delegate-search"]
    args += ["--name", name.trimmingCharacters(in: .whitespacesAndNewlines)]
    if choices.allowed.contains("ollama") { args += ["--model", model] }
    if choices.allowed.contains("opencode") && !choices.custom.contains("opencode") {
      args += ["--opencode-model", choices.opencode_model.trimmingCharacters(in: .whitespacesAndNewlines)]
    }
    args += choices.allowed.isEmpty ? ["--disable-all"] : ["--allow"] + choices.allowed
    pending = true
    Engine.capture(args) { result in
      self.pending = false
      if result.ok { self.sheet = nil } else { self.problem = result.text }
    }
  }
}
