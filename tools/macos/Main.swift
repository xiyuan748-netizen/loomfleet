import SwiftUI

@main
final class Loomfleet: NSObject, NSApplicationDelegate {
  let controller = Controller()
  var window: NSWindow!
  private var powerItem: NSMenuItem!
  private var readingPower = false
  private struct PowerPreference: Decodable { let enabled: Bool }

  private func updatePower(_ setting: String? = nil) {
    guard powerItem != nil, !readingPower else { return }
    readingPower = true
    powerItem.isEnabled = false
    let arguments = setting.map { ["awake", $0] } ?? ["awake"]
    Engine.capture(arguments) { result in
      self.readingPower = false
      self.powerItem.isEnabled = true
      if result.ok, let value = result.decode(PowerPreference.self) {
        self.powerItem.state = value.enabled ? .on : .off
      } else if setting != nil {
        let alert = NSAlert()
        alert.messageText = self.controller.t(
          "Couldn’t update this Mac’s display preference", "无法更改本机的常亮偏好")
        alert.informativeText = result.text
        alert.runModal()
      }
    }
  }

  @objc private func togglePower() {
    updatePower(powerItem.state == .on ? "off" : "on")
  }

  func applicationDidBecomeActive(_ notification: Notification) {
    updatePower()
  }

  static func main() {
    let args = Array(CommandLine.arguments.dropFirst())
    if args.first == "--cli" { Engine.exec(Array(args.dropFirst())) }
    if args.first == "--self-test" { Engine.exec(["demo", "--burst"]) }

    let application = NSApplication.shared
    let delegate = Loomfleet()
    #if QA
      if args.first == "--qa" {
        application.setActivationPolicy(.prohibited)
        runChecks(delegate.controller, Array(args.dropFirst()))
        return
      }
    #endif
    application.setActivationPolicy(.regular)
    application.delegate = delegate
    withExtendedLifetime(delegate) { application.run() }
  }

  func applicationDidFinishLaunching(_ notification: Notification) {
    let name = "Loomfleet"
    let menu = NSMenu()
    let main = NSMenuItem()
    let lang = controller.chinese
    let appMenu = NSMenu()
    appMenu.addItem(
      withTitle: lang ? "关于 Loomfleet" : "About Loomfleet",
      action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
    appMenu.addItem(.separator())
    powerItem = appMenu.addItem(
      withTitle: lang ? "运行总控或执行端时保持屏幕常亮" : "Keep Display On While Hosting or Working",
      action: #selector(togglePower), keyEquivalent: "")
    powerItem.target = self
    powerItem.state = .on
    updatePower()
    appMenu.addItem(.separator())
    appMenu.addItem(
      withTitle: lang ? "显示窗口" : "Show Window",
      action: #selector(showWindow), keyEquivalent: "0"
    ).target = self
    appMenu.addItem(
      withTitle: lang ? "隐藏 Loomfleet" : "Hide Loomfleet",
      action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
    appMenu.addItem(.separator())
    appMenu.addItem(
      withTitle: lang ? "退出 Loomfleet" : "Quit Loomfleet",
      action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
    main.submenu = appMenu
    menu.addItem(main)
    let edit = NSMenuItem()
    let editMenu = NSMenu(title: lang ? "编辑" : "Edit")
    for (en, zh, selector, key) in [
      ("Undo", "撤销", "undo:", "z"), ("Redo", "重做", "redo:", "Z"),
      ("Cut", "剪切", "cut:", "x"), ("Copy", "复制", "copy:", "c"),
      ("Paste", "粘贴", "paste:", "v"), ("Select All", "全选", "selectAll:", "a"),
    ] {
      editMenu.addItem(
        withTitle: lang ? zh : en, action: NSSelectorFromString(selector), keyEquivalent: key)
    }
    edit.submenu = editMenu
    menu.addItem(edit)
    let win = NSMenuItem()
    let winMenu = NSMenu(title: lang ? "窗口" : "Window")
    winMenu.addItem(
      withTitle: lang ? "最小化" : "Minimize", action: #selector(NSWindow.performMiniaturize(_:)),
      keyEquivalent: "m")
    winMenu.addItem(
      withTitle: lang ? "关闭窗口" : "Close Window", action: #selector(NSWindow.performClose(_:)),
      keyEquivalent: "w")
    win.submenu = winMenu
    menu.addItem(win)
    NSApp.mainMenu = menu

    window = NSWindow(
      contentRect: NSRect(x: 0, y: 0, width: 516, height: 536),
      styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.title = name
    window.contentView = NSHostingView(rootView: MainWindow(app: controller))
    window.center()
    showWindow()
    controller.refresh(resume: true)
  }

  @objc func showWindow() {
    if window.isMiniaturized { window.deminiaturize(nil) }
    window.makeKeyAndOrderFront(nil)
    NSApp.activate(ignoringOtherApps: true)
  }

  func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool
  {
    showWindow()
    return true
  }

  func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
    !controller.ownsService
  }

  func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
    controller.quit()
  }
}
