#if QA
  import SwiftUI

  @MainActor
  func runChecks(_ controller: Controller, _ args: [String]) {
    guard ProcessInfo.processInfo.environment["LOOM_QA"] == "1",
      ProcessInfo.processInfo.environment["LOOM_BIND"] == "127.0.0.1",
      ProcessInfo.processInfo.environment["LOOM_HOME"]?.isEmpty == false
    else { exit(2) }
    func wait(_ condition: () -> Bool, timeout: Double = 30) {
      let end = Date().addingTimeInterval(timeout)
      while !condition() && Date() < end {
        RunLoop.current.run(until: Date().addingTimeInterval(0.05))
      }
      if !condition() {
        print("Failed", controller.role, controller.phase.rawValue, controller.problem)
        exit(1)
      }
    }
    func snapshot<V: View>(_ view: V, _ name: String) {
      let host = NSHostingView(rootView: view)
      let size = host.fittingSize
      let frame = NSRect(origin: .zero, size: size)
      let window = NSWindow(
        contentRect: frame, styleMask: .borderless, backing: .buffered, defer: false)
      window.contentView = host
      window.appearance = NSAppearance(named: name.contains("dark") ? .darkAqua : .aqua)
      host.frame = frame
      host.layoutSubtreeIfNeeded()
      window.displayIfNeeded()
      let image = host.bitmapImageRepForCachingDisplay(in: frame)!
      host.cacheDisplay(in: frame, to: image)
      try! image.representation(using: .png, properties: [:])!.write(
        to: URL(fileURLWithPath: args[0]).appendingPathComponent(name + ".png"))
    }
    let scratch = URL(fileURLWithPath: args[0]).appendingPathComponent("path-test")
    let fs = FileManager.default
    for version in ["node-v9", "node-v22.1.0", "node-v23-local"] {
      let bin = scratch.appendingPathComponent(".local/share/\(version)/bin")
      try! fs.createDirectory(at: bin, withIntermediateDirectories: true)
      try! fs.createSymbolicLink(
        at: bin.appendingPathComponent("node"),
        withDestinationURL: URL(fileURLWithPath: "/usr/bin/true"))
    }
    let paths = Engine.searchPath(".:/usr/bin:/usr/bin", home: scratch)
    precondition(paths.contains("/.opencode/bin"))
    precondition(!paths.contains("v23-local") && paths.hasPrefix("/usr/bin:/opt/homebrew/bin"))
    precondition(paths.range(of: "node-v22")!.lowerBound < paths.range(of: "node-v9")!.lowerBound)
    try! fs.removeItem(at: scratch)
    controller.refresh()
    wait { controller.phase == .idle }
    if args.count > 1 && args[1] == "worker" {
      if controller.role == "worker" {
        controller.startWorker()
      } else {
        precondition(controller.role == "new")
        let ticket = URL(fileURLWithPath: args[0]).appendingPathComponent("private.json")
        controller.previewInvite(ticket)
        wait { controller.sheet == .invitation }
        precondition(controller.invitation?.code.count == 19)
        // Confirm the reviewed bytes even if the temporary file changes.
        try! Data("{}".utf8).write(to: ticket)
        controller.join()
      }
      wait { controller.phase == .ready }
      print("ONLINE")
      fflush(stdout)
      wait({ controller.phase == .reconnecting }, timeout: 45)
      print("OFFLINE")
      fflush(stdout)
      wait({ controller.phase == .ready }, timeout: 75)
      print("RECONNECTED")
      fflush(stdout)
      controller.stop()
      wait { controller.phase == .idle }
      print("WORKER_PASS")
      return
    }

    precondition(controller.role == "new")
    controller.chinese = true
    snapshot(MainWindow(app: controller), "new-cn")
    controller.previous = URL(fileURLWithPath: args[0]).appendingPathComponent("Loomfleet")
    controller.role = "upgrade"
    snapshot(MainWindow(app: controller), "upgrade-cn")
    controller.role = "new"
    controller.previous = nil
    controller.chinese = false
    snapshot(MainWindow(app: controller), "new-en")
    snapshot(MainWindow(app: controller), "dark-en")
    controller.agents()
    wait { controller.inventory != nil }
    controller.sheet = nil
    var choices = controller.inventory!
    choices.detected = ["codex", "claude", "ollama", "opencode"]
    choices.allowed = ["ollama", "opencode"]
    choices.model = "example"
    controller.inventory = choices
    snapshot(SheetWindow(app: controller, selection: .agents), "settings-en")
    controller.chinese = true
    choices.allowed = ["opencode"]
    controller.inventory = choices
    snapshot(SheetWindow(app: controller, selection: .agents), "settings-opencode-cn")
    controller.chinese = false
    controller.doctor()
    wait { controller.diagnostics != nil }
    controller.sheet = nil
    snapshot(SheetWindow(app: controller, selection: .doctor), "check-en")
    controller.demo()
    wait({ controller.phase == .demoDone }, timeout: 90)
    snapshot(MainWindow(app: controller), "demo-en")
    controller.phase = .idle
    controller.startHub()
    wait { controller.phase == .ready }
    snapshot(MainWindow(app: controller), "hub-en")
    let second = Controller()
    second.refresh(resume: true)
    wait { second.phase == .external }
    precondition(!second.ownsService)
    controller.stop()
    wait { controller.phase == .idle }
    controller.refresh(resume: true)
    wait { controller.phase == .ready }
    controller.stop()
    wait { controller.phase == .idle }
    print("DESKTOP_PASS")
  }
#endif
