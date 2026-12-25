import SwiftUI

struct SheetWindow: View {
  @ObservedObject var app: Controller
  let selection: Sheet
  func t(_ en: String, _ zh: String) -> String { app.t(en, zh) }

  var body: some View {
    VStack(alignment: .leading, spacing: 16) {
      switch selection {
      case .invitation:
        if let invitation = app.invitation {
          Text(t("Trust this hub?", "要连接这台总控吗？")).font(.title2.bold())
          Text(
            t(
              "Only join a hub you know. Its operator can assign file tasks and run tools you have enabled on this Mac.",
              "请只连接你信任的总控。总控可分配文件任务，并使用你在这台 Mac 上已启用的工具。")
          )
          .fixedSize(horizontal: false, vertical: true)
          Text(
            t(
              "Compare this code with the hub over a separate trusted channel.",
              "请通过另一个可信渠道，和总控核对识别码。")
          )
          .fixedSize(horizontal: false, vertical: true)
          Text(invitation.code).font(.title2.monospaced().weight(.medium)).textSelection(.enabled)
          if let reference = invitation.reference {
            HStack {
              Text(t("Invitation reference", "邀请编号")).foregroundStyle(.secondary)
              Text(reference).font(.body.monospaced()).textSelection(.enabled)
            }
          }
          if invitation.signal != nil {
            Text(t("This build supports direct connections only.", "此版本仅支持直连。")).foregroundStyle(
              .secondary)
          }
          ScrollView {
            VStack(alignment: .leading, spacing: 8) {
              ForEach(invitation.hosts.indices, id: \.self) { i in
                let name = invitation.hosts[i]
                let host = name.contains(":") ? "[\(name)]" : name
                Text("\(host):\(invitation.port)").font(.body.monospaced())
                  .textSelection(.enabled)
              }
            }.frame(maxWidth: .infinity, alignment: .leading)
          }.frame(maxHeight: 96)
          HStack {
            Spacer()
            Button(t("Cancel", "取消")) { app.sheet = nil }.keyboardShortcut(.cancelAction)
            Button(t("Join hub", "确认连接"), action: app.join).buttonStyle(.borderedProminent)
          }
        }
      case .agents:
        if let inventory = app.inventory {
          SettingsView(app: app, choices: inventory)
        }
      case .doctor:
        if let d = app.diagnostics {
          Text(t("System check", "本机诊断")).font(.title2.bold())
          Text("\(d.os) · \(d.arch) · Python \(d.python)").foregroundStyle(.secondary)
          ScrollView {
            VStack(alignment: .leading, spacing: 14) {
              ForEach(d.checks.indices, id: \.self) { i in
                let item = d.checks[i]
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                  Image(systemName: symbol(item.status))
                    .foregroundColor(color(item.status))
                    .accessibilityLabel(item.status)
                  VStack(alignment: .leading, spacing: 4) {
                    Text(name(item.check)).font(.body.weight(.semibold))
                    Text(item.detail).foregroundStyle(.secondary)
                      .fixedSize(horizontal: false, vertical: true)
                  }
                }
              }
            }.textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
          }.frame(maxHeight: 350)
          HStack {
            Spacer()
            Button(t("Done", "完成")) { app.sheet = nil }.keyboardShortcut(.defaultAction)
          }
        }
      }
    }
    .padding(26).frame(width: 462).controlSize(.large)
    .background(Color(nsColor: .windowBackgroundColor))
    .alert(
      t("Check your settings", "请检查设置"),
      isPresented: Binding(
        get: { !app.problem.isEmpty },
        set: { if !$0 { app.problem = "" } })
    ) {
      Button(t("OK", "知道了")) { app.problem = "" }
    } message: {
      Text(app.problem)
    }
  }

  func name(_ check: String) -> String {
    if app.chinese {
      return [
        "storage": "磁盘空间", "private_directory": "配置目录权限", "model_cli": "模型权限",
        "tools": "内置与自定义工具", "interfaces": "网络接口", "worker_tls": "传输证书",
        "database": "数据库", "hub": "总控", "queue": "任务队列", "identity": "执行端身份",
      ][check] ?? check
    }
    return check.replacingOccurrences(of: "_", with: " ").capitalized
  }

  func symbol(_ status: String) -> String {
    switch status {
    case "ok": return "checkmark.circle.fill"
    case "warning": return "exclamationmark.triangle.fill"
    case "error": return "xmark.circle.fill"
    default: return "info.circle"
    }
  }

  func color(_ status: String) -> Color {
    switch status {
    case "ok": return .green
    case "warning": return .orange
    case "error": return .red
    default: return .secondary
    }
  }
}

struct SettingsView: View {
  @ObservedObject var app: Controller
  @State var choices: Inventory
  @State var temporary: Bool
  @State private var modelOptions: [String] = []
  @State private var listing = false
  @State private var checkingCLI = false
  @State private var cliReport: String?
  private struct CLICheck: Decodable {
    let ok: Bool
    let message: String
  }

  private func checkOpenCode() {
    checkingCLI = true
    Engine.capture(["opencode-check"]) { result in
      checkingCLI = false
      guard let check = result.decode(CLICheck.self) else {
        cliReport = t("Couldn’t run the local CLI check.", "无法完成本机命令行检查。")
        return
      }
      cliReport = check.message
      if result.ok && check.ok {
        cliReport = check.message + "\n" + t(
          "Required options are available. This check did not test sign-in or call a model.",
          "所需参数可用。本次检查未验证登录，也没有调用模型。")
      }
    }
  }

  private struct Models: Decodable { let models: [String] }
  private func refreshModels() {
    listing = true
    Engine.capture(["local-models"]) { result in
      listing = false
      guard result.ok, let list = result.decode(Models.self) else {
        app.problem = t("Open Ollama on this Mac and try again.", "请在此 Mac 上启动 Ollama 后重试。")
        return
      }
      modelOptions = list.models
      if modelOptions.isEmpty {
        app.problem = t(
          "No local models found. Install a model in Ollama first.", "没有找到本地模型。请先在 Ollama 中安装模型。")
      }
    }
  }

  init(app: Controller, choices: Inventory) {
    self.app = app
    var inventory = choices
    if !inventory.detected.contains("ollama") { inventory.detected.append("ollama") }
    _choices = State(initialValue: inventory)
    _temporary = State(initialValue: choices.cache_mib == 0)
  }

  func t(_ en: String, _ zh: String) -> String { app.t(en, zh) }

  var body: some View {
    VStack(alignment: .leading, spacing: 16) {
      Text(t("Worker settings", "执行端设置")).font(.title2.bold())
      TextField(t("Computer name", "电脑名称"), text: $choices.name)
      Toggle(t("Use a temporary cache for new file tasks", "新文件任务只使用临时缓存"), isOn: $temporary)
      Divider()
      Text(t("Allowed AI adapters", "允许使用的模型")).font(.headline)
      if choices.detected.isEmpty {
        Text(
          t(
            "No supported command-line tools detected. File tools will still work.",
            "没有检测到已支持的模型命令行程序，文件工具仍可用。")
        )
        .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      } else {
        ScrollView {
          VStack(alignment: .leading, spacing: 10) {
            ForEach(choices.detected, id: \.self) { name in
              Toggle(
                name == "ollama" ? t("Ollama · local", "Ollama · 本机") :
                  (name == "opencode" && !choices.custom.contains(name) ? "OpenCode" : name),
                isOn: Binding(
                  get: { choices.allowed.contains(name) },
                  set: { on in
                    choices.allowed.removeAll { $0 == name }
                    if on { choices.allowed.append(name) }
                  }))
              if name == "opencode" && !choices.custom.contains(name) && choices.allowed.contains(name) {
                TextField(
                  t("provider/model (blank for the OpenCode default)", "provider/model（留空使用 OpenCode 默认模型）"),
                  text: $choices.opencode_model)
                HStack {
                  Button(checkingCLI ? t("Checking…", "检查中…") : t("Check CLI", "检查命令行"),
                         action: checkOpenCode)
                    .controlSize(.regular).disabled(checkingCLI)
                  Text(t("Checks options without a model call.", "只检查本机参数，不调用模型。"))
                    .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
              }
              if name == "ollama" && choices.allowed.contains(name) {
                HStack {
                  TextField(t("Installed Ollama model", "已安装的 Ollama 模型"), text: $choices.model)
                  if modelOptions.isEmpty {
                    Button(t("Find models", "查看本机模型"), action: refreshModels).disabled(listing)
                  } else {
                    Menu(t("Select", "选择")) {
                      ForEach(modelOptions, id: \.self) { model in
                        Button(model) { choices.model = model }
                      }
                      Divider()
                      Button(t("Refresh", "刷新"), action: refreshModels)
                    }.fixedSize()
                  }
                }
              }
            }
          }.frame(maxWidth: .infinity, alignment: .leading)
            .padding(3)
        }.frame(
          height: min(
            228,
            CGFloat(choices.detected.count) * 30 + (choices.allowed.contains("ollama") ? 42 : 0)
              + (choices.allowed.contains("opencode") ? 102 : 0)))
      }
      Toggle(t("Let the hub enable public web search", "允许总控按 Agent 开启公开网页搜索"), isOn: $choices.delegate_search)
      if !choices.detected.contains("opencode") {
        Text(t("To use OpenCode, install its CLI on this Mac and reopen settings.",
               "需要 OpenCode 时，请在本机安装命令行版，再重新打开设置。"))
          .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      }
      Text(
        t(
          "Enabled adapters may share selected data with the provider and incur charges. Saving applies to new tasks on this Mac.",
          "启用模型可能会向服务商发送所选资料并产生费用。保存后对本机新任务生效。")
      )
      .font(.callout).lineSpacing(3).foregroundStyle(.secondary)
      .fixedSize(horizontal: false, vertical: true)
      HStack {
        Spacer()
        Button(t("Cancel", "取消")) { app.sheet = nil }.keyboardShortcut(.cancelAction)
        Button(t("Save", "保存")) {
          var changes = choices
          changes.allowed = choices.allowed.filter { choices.detected.contains($0) }
          let cache = temporary ? 0 : (choices.cache_mib == 0 ? 512 : choices.cache_mib)
          app.save(changes, model: choices.model, name: choices.name, cache: cache)
        }.buttonStyle(.borderedProminent)
      }
    }.disabled(app.pending)
      .alert(t("OpenCode CLI check", "OpenCode 命令行检查"),
             isPresented: Binding(get: { cliReport != nil }, set: { if !$0 { cliReport = nil } })) {
        Button(t("Done", "完成")) { cliReport = nil }
      } message: {
        Text(cliReport ?? "")
      }
  }
}
