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
    let user = FileManager.default.homeDirectoryForCurrentUser.path
    env["PATH"] = [
      system, "/opt/homebrew/bin", "/usr/local/bin",
      "\(user)/.local/bin", "/Applications/Codex.app/Contents/Resources",
    ]
    .joined(separator: ":")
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
  var detected, allowed, active: [String]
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
  let code: String
  let signal: String?
}

struct WorkerEvent: Decodable {
  let worker: String
}
