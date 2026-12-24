import SwiftUI
import UniformTypeIdentifiers

struct Decision: View {
  @Environment(\.colorScheme) var scheme
  @State private var hovered = false
  let icon: String
  let title, hint: String
  var primary = false
  var danger = false
  let action: () -> Void

  var body: some View {
    let tint = danger ? Color.red : Color.accentColor
    Button(action: action) {
      HStack(spacing: 15) {
        Image(systemName: icon)
          .font(.system(size: 19, weight: .medium))
          .foregroundStyle(primary ? .white : tint)
          .frame(width: 39, height: 39)
          .background(
            (primary ? Color.white : tint).opacity(primary ? 0.16 : 0.10),
            in: RoundedRectangle(cornerRadius: 11))
        VStack(alignment: .leading, spacing: 5) {
          Text(title).font(.system(size: 15, weight: .semibold))
            .foregroundStyle(primary ? .white : Color.primary)
          Text(hint).font(.system(size: 12.5))
            .foregroundStyle(primary ? .white.opacity(0.91) : Color.secondary)
            .fixedSize(horizontal: false, vertical: true)
        }
        Spacer(minLength: 5)
        Image(systemName: "chevron.right").font(.system(size: 12, weight: .semibold))
          .foregroundStyle(primary ? .white : Color.secondary)
      }
      .padding(.horizontal, 17).frame(maxWidth: .infinity, minHeight: 76)
      .background(
        primary
          ? Color(red: 0.265, green: 0.218, blue: 0.79)
          : Color(nsColor: .controlBackgroundColor),
        in: RoundedRectangle(cornerRadius: 15)
      )
      .overlay {
        RoundedRectangle(cornerRadius: 15)
          .stroke(
            hovered
              ? (primary ? Color.white.opacity(0.55) : tint)
              : Color.primary.opacity(scheme == .dark ? 0.14 : 0.1), lineWidth: 1)
      }
      .contentShape(RoundedRectangle(cornerRadius: 15))
    }
    .buttonStyle(.plain)
    .onHover { hovered = $0 }
  }
}

struct MainWindow: View {
  @ObservedObject var app: Controller
  @State var acceptingInvite = false

  func t(_ en: String, _ zh: String) -> String { app.t(en, zh) }

  private var heading: String {
    switch app.phase {
    case .loading: return t("Reading this Mac’s settings…", "正在读取本机配置…")
    case .starting: return t("Starting the hub…", "正在启动总控…")
    case .connecting: return t("Connecting to your hub…", "正在连接总控…")
    case .reconnecting: return t("Waiting for the hub", "等待总控恢复连接")
    case .ready:
      return app.isHub ? t("Your hub is running", "总控运行中") : t("Ready for tasks", "在线，等待接单")
    case .busy: return t("Working on a task", "正在执行任务")
    case .external: return t("Already running on this Mac", "本机已有实例在运行")
    case .stopping: return t("Disconnecting…", "正在断开连接…")
    case .demo: return t("Checking three workers…", "正在验证三个执行端…")
    case .demoDone: return t("Three workers, verified", "三个执行端均已通过验证")
    case .failed: return t("Couldn’t read this profile", "无法读取本机配置")
    case .idle:
      switch app.role {
      case "upgrade": return t("Continue from Loomfleet 0.2", "继续使用已有的 Loomfleet")
      case "hub": return t("Resume your hub", "恢复总控")
      case "pending": return t("Finish connecting this Mac", "继续连接这台 Mac")
      case "worker": return t("Reconnect this Mac", "重新连接这台 Mac")
      default: return t("How will you use this Mac?", "这台 Mac 要做什么？")
      }
    }
  }

  private var subtitle: String {
    switch app.phase {
    case .external: return t("The other instance controls this connection.", "请在启动连接的应用或终端中停止它。")
    case .ready, .busy:
      return t(
        "You can close this window. Quitting the app stops this connection.",
        "关闭窗口后仍会运行。退出应用会停止本次连接。")
    case .reconnecting:
      return t(
        "Loomfleet will retry automatically. Check the network and hub.", "正在自动重试。请检查总控和本机的网络连接。")
    case .demo:
      return t("Sending sample files to separate processes on this Mac.", "在本机的独立进程间传递示例文件。")
    case .demoDone:
      return t("Each worker returned a matching file checksum.", "三个执行端回传的文件校验值均与原件一致。")
    case .loading, .stopping, .starting, .connecting: return t("Keep this app open.", "请保持应用运行。")
    case .failed: return t("Run a system check before trying again.", "请先运行本机诊断。")
    case .idle:
      if app.role == "upgrade" {
        return t(
          "Finish any pending tasks and close the old app first. Your existing profile and project files stay in place. Only use this version after import.",
          "请先处理未完成的任务并关闭旧程序。旧配置和项目文件都保留在原处。导入成功后请只运行这个版本。")
      }
      if app.role == "new" {
        return t(
          "Keep your project on one computer and share only the files each task needs.",
          "项目保存在一台电脑上，按需分发各项任务所需的文件。")
      }
      return t("Your profile stays on this Mac.", "身份与权限配置保留在本机。")
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 0) {
      HStack(spacing: 10) {
        Image(nsImage: NSApp.applicationIconImage)
          .resizable().frame(width: 39, height: 39)
        Text("Loomfleet").font(.system(size: 19, weight: .bold))
        if !app.version.isEmpty {
          Text("v" + app.version).foregroundStyle(.secondary).font(.system(size: 11.5))
        }
        Spacer()
        Button(app.chinese ? "English" : "简体中文") { app.chinese.toggle() }
          .buttonStyle(.bordered).controlSize(.regular)
      }
      .padding(.bottom, 30)
      HStack(spacing: 10) {
        if [.busy, .demo, .stopping, .connecting, .starting, .loading].contains(app.phase) {
          ProgressView().controlSize(.small)
        } else if [.ready, .demoDone].contains(app.phase) {
          Image(systemName: "checkmark.circle.fill").font(.title2).foregroundStyle(.green)
        } else if [.reconnecting, .failed].contains(app.phase) {
          Image(systemName: "exclamationmark.triangle.fill").font(.title2).foregroundStyle(.orange)
        }
        Text(heading).font(.system(size: 25, weight: .bold))
      }
      Text(subtitle).font(.system(size: 13.5)).foregroundStyle(.secondary)
        .lineSpacing(3).fixedSize(horizontal: false, vertical: true).padding(.top, 7)
      VStack(spacing: 10) { actions }.padding(.top, 23)
      Spacer(minLength: 18)
      Divider()
      HStack(spacing: 19) {
        Button(action: app.doctor) {
          Label(t("System check", "本机诊断"), systemImage: "stethoscope")
        }
        Button(action: app.agents) {
          Label(t("Worker settings", "执行端设置"), systemImage: "slider.horizontal.3")
        }
        Spacer()
        if app.pending { ProgressView().controlSize(.small) }
      }
      .disabled(app.pending || app.phase == .loading || app.role == "upgrade")
      .buttonStyle(.link).font(.system(size: 13, weight: .medium)).padding(.top, 17)
    }
    .padding(.horizontal, 29).padding(.vertical, 24)
    .frame(width: 516, height: 536)
    .background(Color(nsColor: .windowBackgroundColor))
    .overlay {
      if acceptingInvite && app.phase == .idle && ["new", "pending"].contains(app.role) {
        RoundedRectangle(cornerRadius: 14).strokeBorder(Color.accentColor, lineWidth: 3)
          .padding(6).allowsHitTesting(false)
      }
    }
    .onDrop(of: [.fileURL], isTargeted: $acceptingInvite) { providers in
      guard providers.count == 1, let provider = providers.first, app.phase == .idle,
        ["new", "pending"].contains(app.role)
      else { return false }
      provider.loadDataRepresentation(forTypeIdentifier: UTType.fileURL.identifier) { data, _ in
        guard let data, let url = URL(dataRepresentation: data, relativeTo: nil) else { return }
        DispatchQueue.main.async { app.previewInvite(url) }
      }
      return true
    }
    .sheet(item: $app.sheet, onDismiss: app.clearInvite) { choice in
      SheetWindow(app: app, selection: choice)
    }
    .alert(
      t("Loomfleet needs attention", "操作未完成"),
      isPresented: Binding(
        get: { !app.problem.isEmpty && app.sheet == nil },
        set: { if !$0 { app.problem = "" } })
    ) {
      Button(t("OK", "知道了")) { app.problem = "" }
    } message: {
      Text(app.problem)
    }
  }

  @ViewBuilder var actions: some View {
    if app.phase == .demoDone {
      Text(app.demoText).font(.system(size: 12, design: .monospaced))
        .textSelection(.enabled).lineSpacing(4).padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 12))
      Decision(
        icon: "arrow.left", title: t("Back to setup", "返回设置"),
        hint: t("The temporary demo has been removed.", "演示临时文件已清理。"),
        primary: true
      ) { app.phase = .idle }
    } else if app.running {
      if app.isHub && [.ready, .external].contains(app.phase) {
        Decision(
          icon: "rectangle.on.rectangle", title: t("Open dashboard", "打开总控台"),
          hint: t("Invite computers, assign work and inspect results.", "邀请电脑、分配任务和查看成果。"),
          primary: true, action: app.panel)
      }
      if app.ownsService && app.phase != .stopping {
        Decision(
          icon: "stop.circle",
          title: app.phase == .demo ? t("End demo", "停止演示") : t("Stop", "停止运行"),
          hint: t("Keep the local profile for next time.", "保留本机配置，下次可继续使用。"),
          danger: true, action: app.stop)
      }
    } else if app.phase == .failed {
      Decision(
        icon: "arrow.clockwise", title: t("Try again", "重试"),
        hint: t("Reload your local profile.", "重新读取本机配置。")
      ) { app.refresh() }
    } else if app.phase == .idle && app.role == "upgrade" {
      let hub = app.previous?.lastPathComponent == "Loomfleet"
      Decision(
        icon: "square.and.arrow.down",
        title: hub ? t("Import the hub", "导入已有总控") : t("Import the worker", "导入执行端身份"),
        hint: hub
          ? t(
            "Keep history, pairings and limits. Review models and automation again.",
            "保留任务记录、设备配对和额度。重新确认模型及自动写入权限。")
          : t("Keep this Mac’s pairing. Select local tools again.", "保留与总控的配对，重新选择本机工具。"),
        primary: true, action: app.migrate)
      Decision(
        icon: "arrow.right", title: t("Skip for now", "暂不导入"),
        hint: t("Set up a separate profile or try a demo.", "另建配置，或先试用本机演示。")
      ) {
        app.role = "new"
        app.previous = nil
      }
    } else if app.phase == .idle {
      if ["new", "hub"].contains(app.role) {
        Decision(
          icon: "desktopcomputer", title: t("Start a hub", "用这台 Mac 做总控"),
          hint: t(
            "Keep project files here and assign tasks to other computers.",
            "保管项目文件，向其他电脑分配任务。"),
          primary: true, action: app.startHub)
      }
      if ["worker", "pending"].contains(app.role) {
        Decision(
          icon: "arrow.triangle.2.circlepath", title: t("Reconnect", "恢复接单"),
          hint: t("Reuse the identity on this Mac.", "使用已保存的身份重新连接。"),
          primary: true, action: app.startWorker)
      }
      if ["new", "pending"].contains(app.role) {
        Decision(
          icon: "envelope.open", title: t("Join with an invitation", "用邀请文件加入"),
          hint: t("Choose a JSON file from a hub you trust.", "从可信总控发来的 JSON 文件导入连接。"),
          action: app.selectInvite)
      }
      Decision(
        icon: "play.circle", title: t("Try a local demo", "体验本机演示"),
        hint: t(
          "Try three sample workers. No account or other Mac needed.",
          "模拟三个执行端，无需账号或其他电脑。"),
        action: app.demo)
    }
  }
}
