import Foundation

// Notes in the same format as the desktop and Android apps: plain Markdown files in a folder, sub-folders are
// notebooks, deleted notes go to .trash/, pinned + colour live in .digonto-notes.json. The folder is the app's
// own one (seen in the Files app under On My iPhone › Digonto Notes) or one you choose.

struct Note: Identifiable, Hashable {
    let url: URL
    let notebook: String
    let time: Date
    var id: String { url.path }
    var title: String { url.deletingPathExtension().lastPathComponent }
    var key: String { (notebook.isEmpty ? "" : notebook + "/") + url.lastPathComponent }
}

enum Md {
    static let colours = ["", "#D8456A", "#E0662A", "#D9A100", "#1E9E7A", "#1F6FD1", "#7B3FE4", "#8A8A8A"]

    static func safeName(_ title: String) -> String {
        var t = title.replacingOccurrences(of: "[\\\\/:*?\"<>|\\x00-\\x1f]", with: " ", options: .regularExpression)
        t = t.trimmingCharacters(in: .whitespaces).trimmingCharacters(in: CharacterSet(charactersIn: "."))
        t = t.replacingOccurrences(of: "\\s+", with: " ", options: .regularExpression)
        if t.count > 80 { t = String(t.prefix(80)) }
        return t.isEmpty ? "Untitled" : t
    }

    static func free(_ taken: Set<String>, _ title: String, ext: String = ".md") -> String {
        let name = safeName(title)
        let low = Set(taken.map { $0.lowercased() })
        var f = name + ext
        var k = 2
        while low.contains(f.lowercased()) { f = "\(name) (\(k))\(ext)"; k += 1 }
        return f
    }

    static func preview(_ title: String, _ body: String, n: Int = 110) -> String {
        var lines = body.split(separator: "\n").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty && !$0.hasPrefix("![") }
        if let f = lines.first, f.trimmingCharacters(in: CharacterSet(charactersIn: "# ")) == title { lines.removeFirst() }
        var t = lines.map { $0.replacingOccurrences(of: "^[#>\\-*+\\d.\\s]+|\\[[ xX]\\]\\s*", with: "", options: .regularExpression) }.joined(separator: " ")
        t = t.replacingOccurrences(of: "\\[([^\\]]*)\\]\\([^)]*\\)", with: "$1", options: .regularExpression)
        t = t.replacingOccurrences(of: "(\\*\\*|__|\\*|`|~~)", with: "", options: .regularExpression)
        t = t.replacingOccurrences(of: "\\s+", with: " ", options: .regularExpression).trimmingCharacters(in: .whitespaces)
        return String(t.prefix(n))
    }

    static func matches(_ title: String, _ body: String, _ words: String) -> Bool {
        let w = words.lowercased().split(whereSeparator: { $0.isWhitespace })
        if w.isEmpty { return true }
        let hay = (title + "\n" + body).lowercased()
        return w.allSatisfy { hay.contains($0) }
    }
}

final class Store: ObservableObject {
    static let meta = ".digonto-notes.json"
    static let trash = ".trash"
    static let skip: Set<String> = [trash, "_media", ".stversions", ".git"]

    @Published private(set) var notes: [Note] = []
    @Published private(set) var notebooks: [String] = []
    @Published private(set) var trashed: [Note] = []
    @Published private(set) var root: URL
    @Published private(set) var chosen = false
    @Published private(set) var texts: [String: String] = [:]
    private var metaData: [String: [String: Any]] = [:]
    private let fm = FileManager.default

    init() {
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        root = docs
        if let b = UserDefaults.standard.data(forKey: "folder") {
            var stale = false
            if let u = try? URL(resolvingBookmarkData: b, bookmarkDataIsStale: &stale), u.startAccessingSecurityScopedResource() {
                root = u; chosen = true
            }
        }
        if !chosen && (try? fm.contentsOfDirectory(atPath: docs.path))?.isEmpty ?? true {
            try? "# Welcome\n\nYour notes are plain Markdown files. Share a folder with Digonto Sync to have the same notes on your computers.\n\n- [ ] Write my first note\n"
                .write(to: docs.appendingPathComponent("Welcome.md"), atomically: true, encoding: .utf8)
        }
        reload()
    }

    var folderName: String { chosen ? root.lastPathComponent : "On this iPhone (Digonto Notes)" }

    func use(folder: URL?) {
        if chosen { root.stopAccessingSecurityScopedResource() }
        if let u = folder, u.startAccessingSecurityScopedResource(), let b = try? u.bookmarkData() {
            UserDefaults.standard.set(b, forKey: "folder"); root = u; chosen = true
        } else {
            UserDefaults.standard.removeObject(forKey: "folder")
            root = fm.urls(for: .documentDirectory, in: .userDomainMask)[0]; chosen = false
        }
        reload()
    }

    // MARK: reading
    func reload() {
        loadMeta()
        var list: [Note] = []
        var nbs: [String] = []
        func walk(_ dir: URL, _ nb: String, into: inout [Note], books: Bool) {
            guard let items = try? fm.contentsOfDirectory(at: dir, includingPropertiesForKeys: [.isDirectoryKey, .contentModificationDateKey]) else { return }
            for u in items.sorted(by: { $0.lastPathComponent.lowercased() < $1.lastPathComponent.lowercased() }) {
                let name = u.lastPathComponent
                let v = try? u.resourceValues(forKeys: [.isDirectoryKey, .contentModificationDateKey])
                if v?.isDirectory == true {
                    if books && (Store.skip.contains(name) || name.hasPrefix(".")) { continue }
                    let p = nb.isEmpty ? name : nb + "/" + name
                    if books { nbs.append(p) }
                    walk(u, p, into: &into, books: books)
                } else if !name.hasPrefix("."), ["md", "txt"].contains(u.pathExtension.lowercased()) {
                    into.append(Note(url: u, notebook: nb, time: v?.contentModificationDate ?? .distantPast))
                }
            }
        }
        walk(root, "", into: &list, books: true)
        var tr: [Note] = []
        let tdir = root.appendingPathComponent(Store.trash)
        if fm.fileExists(atPath: tdir.path) { walk(tdir, "", into: &tr, books: false) }
        notebooks = nbs
        var t: [String: String] = [:]
        for n in list { t[n.id] = (try? String(contentsOf: n.url, encoding: .utf8)) ?? "" }
        texts = t
        notes = list.sorted { (pinned($0) ? 0 : 1, -$0.time.timeIntervalSince1970) < (pinned($1) ? 0 : 1, -$1.time.timeIntervalSince1970) }
        trashed = tr.sorted { $0.time > $1.time }
    }

    func read(_ n: Note) -> String { (try? String(contentsOf: n.url, encoding: .utf8)) ?? "" }

    // MARK: meta (pinned, colour)
    private func loadMeta() {
        metaData = [:]
        guard let d = try? Data(contentsOf: root.appendingPathComponent(Store.meta)),
              let j = try? JSONSerialization.jsonObject(with: d) as? [String: [String: Any]] else { return }
        metaData = j
    }

    private func saveMeta() {
        if let d = try? JSONSerialization.data(withJSONObject: metaData, options: [.prettyPrinted, .sortedKeys]) {
            try? d.write(to: root.appendingPathComponent(Store.meta), options: .atomic)
        }
    }

    func pinned(_ n: Note) -> Bool { (metaData[n.key]?["pinned"] as? Bool) == true }
    func colour(_ n: Note) -> String { (metaData[n.key]?["colour"] as? String) ?? "" }

    func setPinned(_ n: Note, _ on: Bool) {
        var m = metaData[n.key] ?? [:]
        if on { m["pinned"] = true } else { m.removeValue(forKey: "pinned") }
        metaData[n.key] = m.isEmpty ? nil : m
        saveMeta(); reload()
    }

    func setColour(_ n: Note, _ c: String) {
        var m = metaData[n.key] ?? [:]
        if c.isEmpty { m.removeValue(forKey: "colour") } else { m["colour"] = c }
        metaData[n.key] = m.isEmpty ? nil : m
        saveMeta(); reload()
    }

    private func moveMeta(_ old: String, _ new: String) {
        if let m = metaData.removeValue(forKey: old) { metaData[new] = m; saveMeta() }
    }

    // MARK: writing
    private func dir(_ nb: String) -> URL {
        let d = nb.isEmpty ? root : root.appendingPathComponent(nb, isDirectory: true)
        try? fm.createDirectory(at: d, withIntermediateDirectories: true)
        return d
    }

    private func names(_ d: URL) -> Set<String> { Set((try? fm.contentsOfDirectory(atPath: d.path)) ?? []) }

    func newNote(_ title: String, notebook: String) -> Note {
        let d = dir(notebook)
        let u = d.appendingPathComponent(Md.free(names(d), title))
        try? "# \(Md.safeName(title))\n\n".write(to: u, atomically: true, encoding: .utf8)
        reload()
        return Note(url: u, notebook: notebook, time: Date())
    }

    func write(_ n: Note, _ text: String) {
        try? text.replacingOccurrences(of: "\r\n", with: "\n").write(to: n.url, atomically: true, encoding: .utf8)
    }

    func rename(_ n: Note, _ title: String) -> Note {
        if Md.safeName(title) == n.title { return n }
        let d = n.url.deletingLastPathComponent()
        let u = d.appendingPathComponent(Md.free(names(d), title, ext: "." + (n.url.pathExtension.isEmpty ? "md" : n.url.pathExtension)))
        guard (try? fm.moveItem(at: n.url, to: u)) != nil else { return n }
        let new = Note(url: u, notebook: n.notebook, time: Date())
        moveMeta(n.key, new.key)
        reload()
        return new
    }

    func addNotebook(_ name: String) {
        let p = name.split(separator: "/").map { Md.safeName(String($0)) }.joined(separator: "/")
        _ = dir(p); reload()
    }

    func delete(_ n: Note) {
        let t = dir(Store.trash)
        let u = t.appendingPathComponent(Md.free(names(t), n.title, ext: "." + n.url.pathExtension))
        try? fm.moveItem(at: n.url, to: u)
        metaData.removeValue(forKey: n.key); saveMeta()
        reload()
    }

    func restore(_ n: Note) {
        let u = root.appendingPathComponent(Md.free(names(root), n.title, ext: "." + n.url.pathExtension))
        try? fm.moveItem(at: n.url, to: u)
        reload()
    }

    func emptyTrash() {
        try? fm.removeItem(at: root.appendingPathComponent(Store.trash))
        reload()
    }
}
