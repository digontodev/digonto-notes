import SwiftUI
import UIKit
import UniformTypeIdentifiers

// Digonto Notes for iPhone and iPad: Markdown notes in a folder, notebooks, pin + colour, ticking tasks,
// search and a trash. Works with the desktop app's notes folder (for example through Digonto Sync). No internet.

enum Dg {
    /// cards and bars: white in light mode, dark plum in dark mode
    static let card = dyn(0xFFFFFF, 0x221A36)
    static let wineFixed = Color(red: 0x8A / 255, green: 0x21 / 255, blue: 0x50 / 255)
    /// a colour that follows the device: light-mode value, dark-mode value
    static func dyn(_ light: UInt32, _ dark: UInt32) -> Color {
        func c(_ v: UInt32) -> UIColor { UIColor(red: CGFloat((v >> 16) & 255) / 255, green: CGFloat((v >> 8) & 255) / 255, blue: CGFloat(v & 255) / 255, alpha: 1) }
        return Color(UIColor { $0.userInterfaceStyle == .dark ? c(dark) : c(light) })
    }
    static let night = Color(red: 0x1D / 255, green: 0x15 / 255, blue: 0x48 / 255)
    static let plum = Color(red: 0x4A / 255, green: 0x1F / 255, blue: 0x6E / 255)
    static let wine = dyn(0x8A2150, 0xFF8FA8)      // text/icons: wine in light, soft rose in dark
    static let ink = dyn(0x1B1040, 0xF3EEFA)
    static let soft = dyn(0x8A7FA6, 0xA99FC4)
    static let paper = dyn(0xF6F2FA, 0x2B2240)
    static let rose = Color(red: 1, green: 0x6F / 255, blue: 0x8E / 255)
    static let amber = Color(red: 1, green: 0xB0 / 255, blue: 0x5A / 255)
    static let deep = dyn(0x2A1241, 0xFFFFFF)
    static let dusk = LinearGradient(colors: [night, plum, wineFixed], startPoint: .topLeading, endPoint: .bottomTrailing)
    static let main = LinearGradient(colors: [rose, amber], startPoint: .leading, endPoint: .trailing)

    static func hex(_ s: String) -> Color {
        let v = UInt32(s.dropFirst(), radix: 16) ?? 0x8A8A8A
        return Color(red: Double(v >> 16 & 0xFF) / 255, green: Double(v >> 8 & 0xFF) / 255, blue: Double(v & 0xFF) / 255)
    }
}

@main
struct DigontoNotesApp: App {
    @StateObject private var store = Store()
    var body: some Scene {
        WindowGroup {
            OpeningHost(title: "Digonto Notes") {
     ListView().environmentObject(store).tint(Dg.wine) 
            }
        }
    }
}

struct ListView: View {
    @EnvironmentObject var store: Store
    @Environment(\.scenePhase) private var phase
    @State private var search = ""
    @State private var notebook: String? = nil      // nil = all notes
    @State private var path: [Note] = []
    @State private var askNotebook = false
    @State private var newBook = ""
    @State private var showTrash = false
    @State private var choosing = false

    private var shown: [Note] {
        store.notes.filter { n in
            (notebook == nil || n.notebook == notebook) && Md.matches(n.title, textOf(n), search)
        }
    }

    private func textOf(_ n: Note) -> String { store.texts[n.id] ?? "" }

    var body: some View {
        NavigationStack(path: $path) {
            VStack(spacing: 0) {
                header
                List {
                    if shown.isEmpty {
                        Text(search.isEmpty ? "No notes here yet. Tap + to write one." : "Nothing matches.")
                            .foregroundStyle(Dg.soft).listRowBackground(Color.clear)
                    }
                    ForEach(shown) { n in
                        NavigationLink(value: n) { Row(note: n, text: textOf(n)) }
                            .swipeActions(edge: .trailing) {
                                Button(role: .destructive) { store.delete(n) } label: { Label("Delete", systemImage: "trash") }
                            }
                            .swipeActions(edge: .leading) {
                                Button { store.setPinned(n, !store.pinned(n)) } label: {
                                    Label(store.pinned(n) ? "Unpin" : "Pin", systemImage: store.pinned(n) ? "pin.slash" : "pin")
                                }.tint(Dg.plum)
                            }
                            .contextMenu {
                                Button(store.pinned(n) ? "Unpin" : "Pin") { store.setPinned(n, !store.pinned(n)) }
                                Menu("Colour") {
                                    ForEach(Md.colours, id: \.self) { c in Button(c.isEmpty ? "None" : c) { store.setColour(n, c) } }
                                }
                                Button("Delete", role: .destructive) { store.delete(n) }
                            }
                    }
                }
                .listStyle(.plain)
                .searchable(text: $search, prompt: "Search notes")
                .refreshable { store.reload() }
            }
            .background(Dg.paper)
            .navigationBarHidden(true)
            .navigationDestination(for: Note.self) { n in EditorView(note: n) }
            .overlay(alignment: .bottomTrailing) {
                Button {
                    let n = store.newNote("New note", notebook: notebook ?? "")
                    path.append(n)
                } label: {
                    Image(systemName: "plus").font(.title2.bold()).foregroundStyle(.white)
                        .frame(width: 60, height: 60).background(Dg.main).clipShape(Circle()).shadow(radius: 6)
                }.padding(22)
            }
            .alert("New notebook", isPresented: $askNotebook) {
                TextField("Name", text: $newBook)
                Button("Add") { if !newBook.isEmpty { store.addNotebook(newBook); notebook = Md.safeName(newBook) }; newBook = "" }
                Button("Cancel", role: .cancel) { newBook = "" }
            }
            .sheet(isPresented: $showTrash) { TrashView().environmentObject(store) }
            .fileImporter(isPresented: $choosing, allowedContentTypes: [.folder]) { r in
                if case .success(let u) = r { store.use(folder: u); notebook = nil }
            }
        }
        .onChange(of: phase) { _, p in if p == .active { store.reload() } }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Digonto Notes").font(.title2.bold()).foregroundStyle(.white)
                    Text(store.folderName).font(.caption).foregroundStyle(.white.opacity(0.75)).lineLimit(1)
                }
                Spacer()
                Menu {
                    Button("New notebook…") { askNotebook = true }
                    Button("Trash (\(store.trashed.count))") { showTrash = true }
                    Divider()
                    Button("Choose notes folder…") { choosing = true }
                    if store.chosen { Button("Use the folder on this iPhone") { store.use(folder: nil); notebook = nil } }
                } label: {
                    Image(systemName: "ellipsis.circle").font(.title2).foregroundStyle(.white)
                }
            }
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    chip("All notes", notebook == nil) { notebook = nil }
                    chip("Top folder", notebook == "") { notebook = "" }
                    ForEach(store.notebooks, id: \.self) { b in chip(b, notebook == b) { notebook = b } }
                }
            }
        }
        .padding(.horizontal, 18).padding(.top, 14).padding(.bottom, 12)
        .background(Dg.dusk)
    }

    private func chip(_ t: String, _ on: Bool, _ go: @escaping () -> Void) -> some View {
        Button(action: go) {
            Text(t).font(.subheadline).padding(.horizontal, 14).padding(.vertical, 7)
                .foregroundStyle(on ? Dg.deep : .white)
                .background(on ? AnyShapeStyle(Dg.main) : AnyShapeStyle(Color.white.opacity(0.14)))
                .clipShape(Capsule())
        }
    }
}

struct Row: View {
    @EnvironmentObject var store: Store
    let note: Note
    let text: String
    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            let c = store.colour(note)
            RoundedRectangle(cornerRadius: 2).fill(c.isEmpty ? Color.clear : Dg.hex(c)).frame(width: 4)
            VStack(alignment: .leading, spacing: 3) {
                HStack {
                    if store.pinned(note) { Image(systemName: "pin.fill").font(.caption).foregroundStyle(Dg.wine) }
                    Text(note.title).font(.headline).foregroundStyle(Dg.ink).lineLimit(1)
                }
                let p = Md.preview(note.title, text)
                if !p.isEmpty { Text(p).font(.subheadline).foregroundStyle(Dg.soft).lineLimit(2) }
                Text([note.notebook.isEmpty ? nil : note.notebook, note.time.formatted(date: .abbreviated, time: .shortened)]
                        .compactMap { $0 }.joined(separator: " · "))
                    .font(.caption2).foregroundStyle(Dg.soft)
            }
        }.padding(.vertical, 4)
    }
}

struct EditorView: View {
    @EnvironmentObject var store: Store
    @Environment(\.scenePhase) private var phase
    @State var note: Note
    @State private var title = ""
    @State private var text = ""
    @State private var loaded = false
    @FocusState private var focus: Bool

    var body: some View {
        VStack(spacing: 0) {
            TextField("Title", text: $title)
                .font(.title2.bold()).foregroundStyle(Dg.ink)
                .padding(.horizontal, 16).padding(.top, 8)
                .onSubmit { save(); focus = true }
            TextEditor(text: $text)
                .font(.body).focused($focus)
                .padding(.horizontal, 11)
                .scrollContentBackground(.hidden)
        }
        .background(Dg.paper)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItemGroup(placement: .keyboard) {
                Button { insert("- [ ] ") } label: { Image(systemName: "checklist") }
                Button { insert("# ") } label: { Image(systemName: "number") }
                Button { insert("- ") } label: { Image(systemName: "list.bullet") }
                Spacer()
                Button("Done") { focus = false; save() }
            }
            ToolbarItem(placement: .topBarTrailing) {
                ShareLink(item: text, subject: Text(title)) { Image(systemName: "square.and.arrow.up") }
            }
        }
        .onAppear {
            guard !loaded else { return }
            title = note.title; text = store.read(note); loaded = true
            if text.trimmingCharacters(in: .whitespacesAndNewlines) == "# \(note.title)" { focus = true }
        }
        .onDisappear { save(); store.reload() }
        .onChange(of: phase) { _, p in if p != .active { save() } }
        .task(id: text) {
            try? await Task.sleep(for: .seconds(1.5))
            if !Task.isCancelled && loaded { store.write(note, text) }
        }
    }

    private func insert(_ s: String) {
        if !text.isEmpty && !text.hasSuffix("\n") { text += "\n" }
        text += s
    }

    private func save() {
        guard loaded else { return }
        store.write(note, text)
        if Md.safeName(title) != note.title {
            let old = note.title
            note = store.rename(note, title)
            // keep the first heading in step with the title, like the desktop app
            if text.hasPrefix("# \(old)\n") || text == "# \(old)" {
                text = "# \(note.title)" + text.dropFirst(2 + old.count)
                store.write(note, text)
            }
        }
    }
}

struct TrashView: View {
    @EnvironmentObject var store: Store
    @Environment(\.dismiss) private var dismiss
    @State private var confirm = false
    var body: some View {
        NavigationStack {
            List {
                if store.trashed.isEmpty { Text("The trash is empty.").foregroundStyle(Dg.soft) }
                ForEach(store.trashed) { n in
                    HStack {
                        Text(n.title).foregroundStyle(Dg.ink)
                        Spacer()
                        Button("Put back") { store.restore(n) }.buttonStyle(.bordered)
                    }
                }
            }
            .navigationTitle("Trash")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Close") { dismiss() } }
                ToolbarItem(placement: .destructiveAction) {
                    Button("Empty", role: .destructive) { confirm = true }.disabled(store.trashed.isEmpty)
                }
            }
            .confirmationDialog("Delete these notes for good?", isPresented: $confirm, titleVisibility: .visible) {
                Button("Empty trash", role: .destructive) { store.emptyTrash() }
            }
        }
    }
}
