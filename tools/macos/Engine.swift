import Darwin
import Foundation

struct CommandResult {
  let ok: Bool
  let text: String

  func decode<T: Decodable>(_ kind: T.Type) -> T? {
    try? JSONDecoder().decode(kind, from: Data(text.utf8))
  }
}

enum Engine {
  static func previousProfile() -> URL? {
    let env = ProcessInfo.processInfo.environment
    let fs = FileManager.default
    guard env["LOOM_HOME"] == nil && env["LOOM_NODE"] == nil,
      let support = fs.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
    else { return nil }
    for (folder, file) in [("Loomfleet", "settings.json"), ("LoomfleetWorker", "local/node.json")] {
      let url = support.appendingPathComponent(folder)
      if fs.fileExists(atPath: url.appendingPathComponent(file).path) { return url }
    }
    return nil
  }

  // Finder applications don't inherit the interactive shell's PATH.
  // Read only known installation directories. Never source shell startup files.
  static func searchPath(_ system: String, home: URL) -> String {
    let fs = FileManager.default
    var directories = system.split(separator: ":").map(String.init).filter { $0.hasPrefix("/") }
    directories += ["/opt/homebrew/bin", "/usr/local/bin"]
    for bin in [".local/bin", ".opencode/bin", ".volta/bin", ".npm-global/bin", ".bun/bin"] {
      directories.append(home.appendingPathComponent(bin).path)
    }
    for (relative, prefix) in [(".local/share", "node-v"), (".nvm/versions/node", "v")] {
      let root = home.appendingPathComponent(relative)
      let listing = (try? fs.contentsOfDirectory(atPath: root.path)) ?? []
      for item in listing.sorted(by: { $0.compare($1, options: .numeric) == .orderedDescending }) {
        let version = item.dropFirst(prefix.count)
        guard item.hasPrefix(prefix), !version.isEmpty,
          version.utf8.allSatisfy({ $0 == 46 || (48...57).contains($0) })
        else { continue }
        let path = root.appendingPathComponent(item + "/bin")
        if fs.isExecutableFile(atPath: path.appendingPathComponent("node").path) {
          directories.append(path.path)
        }
      }
    }
    directories += [
      "/Applications/Codex.app/Contents/Resources", "/Applications/Ollama.app/Contents/Resources",
    ]
    var seen = Set<String>()
    return directories.filter { !$0.contains(":") && seen.insert($0).inserted }.joined(
      separator: ":")
  }

  static var path: URL {
    #if arch(x86_64)
      let arch = "x86_64"
    #else
      let arch = "arm64"
    #endif
    return Bundle.main.resourceURL!.appendingPathComponent("engine-\(arch)/loomfleet")
  }

  static func exec(_ arguments: [String]) -> Never {
    var argv = ([path.path] + arguments).map { strdup($0) }
    argv.append(nil)
    execv(path.path, &argv)
    perror("Loomfleet")
    exit(127)
  }

  static func prepare(_ arguments: [String], output: Pipe) -> Process {
    let process = Process()
    process.executableURL = path
    process.arguments = arguments
    var env = ProcessInfo.processInfo.environment
    let system = env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin"
    env["PATH"] = searchPath(system, home: FileManager.default.homeDirectoryForCurrentUser)
    env["LOOM_EVENTS"] = "1"
    process.environment = env
    process.standardInput = FileHandle.nullDevice
    process.standardOutput = output
    process.standardError = output
    return process
  }

  static func capture(
    _ arguments: [String], input: Data? = nil, completed: @escaping (CommandResult) -> Void
  ) {
    DispatchQueue.global(qos: .userInitiated).async {
      let output = Pipe()
      let process = prepare(arguments, output: output)
      let result: CommandResult
      do {
        let source = Pipe()
        if input != nil { process.standardInput = source }
        try process.run()
        if let input {
          try? source.fileHandleForWriting.write(contentsOf: input)
          try? source.fileHandleForWriting.close()
        }
        let data = output.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        result = CommandResult(
          ok: process.terminationStatus == 0,
          text: String(decoding: data, as: UTF8.self)
            .trimmingCharacters(in: .whitespacesAndNewlines))
      } catch {
        result = CommandResult(ok: false, text: error.localizedDescription)
      }
      DispatchQueue.main.async { completed(result) }
    }
  }

  static func observe(
    _ arguments: [String], input: Data?, line: @escaping (String) -> Void,
    completed: @escaping (Int32) -> Void
  ) throws -> Process {
    let output = Pipe()
    let process = prepare(arguments, output: output)
    let source = Pipe()
    if input != nil { process.standardInput = source }
    try process.run()
    if let input {
      DispatchQueue.global(qos: .userInitiated).async {
        try? source.fileHandleForWriting.write(contentsOf: input)
        try? source.fileHandleForWriting.close()
      }
    }
    DispatchQueue.global(qos: .utility).async {
      var pending = Data()
      while true {
        let data = output.fileHandleForReading.availableData
        if data.isEmpty { break }
        pending.append(data)
        while let end = pending.firstIndex(of: 10) {
          let text = String(decoding: pending[..<end], as: UTF8.self)
          pending.removeSubrange(...end)
          DispatchQueue.main.async { line(text) }
        }
        if pending.count > 8192 { pending.removeAll() }
      }
      process.waitUntilExit()
      DispatchQueue.main.async { completed(process.terminationStatus) }
    }
    return process
  }
}

struct Identity: Decodable {
  let role, version: String
  let running: Bool
}

struct Inventory: Decodable {
  var name: String
  var cache_mib: Int
  var model: String
  var opencode_model: String
  var delegate_search: Bool
  var detected, allowed, active, custom: [String]
}

struct Diagnostics: Decodable {
  struct Check: Decodable {
    let check, detail, status: String
  }
  let os, arch, python: String
  let checks: [Check]
}

struct Invitation: Decodable {
  let hosts: [String]
  let port: Int
  let expires: Int?
  let reference: String?
  let code: String
  let signal: String?
}

struct WorkerEvent: Decodable {
  let worker: String
}
