package dev.digonto.notes

import android.content.Context
import android.net.Uri
import androidx.documentfile.provider.DocumentFile
import org.json.JSONObject
import java.io.File

/**
 * Notes on the phone, in the same format as the desktop app: plain Markdown files in a folder, sub-folders are
 * notebooks, deleted notes go to .trash/, pinned + colour live in .digonto-notes.json. The folder is the app's own
 * one, or one you choose (for example Digonto Sync › Notes, so phone and computers have the same notes).
 */
class Note(val file: DocumentFile, val notebook: String) {
    val title: String get() = (file.name ?: "Untitled").substringBeforeLast('.')
    val key: String get() = (if (notebook.isEmpty()) "" else "$notebook/") + (file.name ?: "")
    val time: Long get() = file.lastModified()
}

class Store(private val ctx: Context) {
    companion object {
        const val META = ".digonto-notes.json"
        const val TRASH = ".trash"
        val SKIP = setOf(TRASH, "_media", ".stversions", ".git")

        fun rootOf(ctx: Context): DocumentFile {
            val saved = ctx.getSharedPreferences("notes", Context.MODE_PRIVATE).getString("tree", null)
            if (saved != null) {
                val d = DocumentFile.fromTreeUri(ctx, Uri.parse(saved))
                if (d != null && d.canWrite()) return d
            }
            val f = File(ctx.getExternalFilesDir(null) ?: ctx.filesDir, "Notes").apply { mkdirs() }
            return DocumentFile.fromFile(f)
        }

        fun useTree(ctx: Context, uri: Uri?) {
            ctx.getSharedPreferences("notes", Context.MODE_PRIVATE).edit().putString("tree", uri?.toString()).apply()
        }

        fun folderName(ctx: Context): String {
            val saved = ctx.getSharedPreferences("notes", Context.MODE_PRIVATE).getString("tree", null)
            return if (saved == null) "On this phone (Digonto Notes)" else Uri.decode(saved).substringAfterLast(':').ifEmpty { "Chosen folder" }
        }
    }

    val root: DocumentFile = rootOf(ctx)
    private var meta = JSONObject()

    init { loadMeta() }

    private fun loadMeta() {
        meta = try {
            root.findFile(META)?.let { f -> ctx.contentResolver.openInputStream(f.uri)?.use { JSONObject(it.readBytes().toString(Charsets.UTF_8)) } } ?: JSONObject()
        } catch (_: Exception) { JSONObject() }
    }

    private fun saveMeta() {
        val f = root.findFile(META) ?: root.createFile("application/octet-stream", META) ?: return
        ctx.contentResolver.openOutputStream(f.uri, "wt")?.use { it.write(meta.toString(1).toByteArray()) }
    }

    fun pinned(n: Note) = meta.optJSONObject(n.key)?.optBoolean("pinned") == true
    fun colour(n: Note) = meta.optJSONObject(n.key)?.optString("colour").orEmpty()

    fun setMeta(n: Note, pinned: Boolean? = null, colour: String? = null) {
        val m = meta.optJSONObject(n.key) ?: JSONObject()
        if (pinned != null) { if (pinned) m.put("pinned", true) else m.remove("pinned") }
        if (colour != null) { if (colour.isEmpty()) m.remove("colour") else m.put("colour", colour) }
        if (m.length() == 0) meta.remove(n.key) else meta.put(n.key, m)
        saveMeta()
    }

    private fun moveMeta(old: String, new: String) {
        meta.optJSONObject(old)?.let { meta.remove(old); meta.put(new, it); saveMeta() }
    }

    private fun dir(notebook: String, make: Boolean = false): DocumentFile? {
        var d = root
        if (notebook.isEmpty()) return d
        for (part in notebook.split('/')) {
            d = d.findFile(part)?.takeIf { it.isDirectory } ?: (if (make) d.createDirectory(part) else null) ?: return null
        }
        return d
    }

    fun notebooks(): List<String> {
        val out = ArrayList<String>()
        fun walk(d: DocumentFile, prefix: String) {
            for (c in d.listFiles().filter { it.isDirectory }.sortedBy { it.name?.lowercase() }) {
                val n = c.name ?: continue
                if (n in SKIP || n.startsWith(".")) continue
                val p = if (prefix.isEmpty()) n else "$prefix/$n"
                out.add(p)
                walk(c, p)
            }
        }
        walk(root, "")
        return out
    }

    fun addNotebook(name: String): String {
        val parts = name.split('/').map { Md.safeName(it) }
        dir(parts.joinToString("/"), make = true)
        return parts.joinToString("/")
    }

    /** notebook null = every note; "" = only the top folder */
    fun notes(notebook: String? = null, trash: Boolean = false): List<Note> {
        val out = ArrayList<Note>()
        fun walk(d: DocumentFile, nb: String) {
            for (c in d.listFiles()) {
                val name = c.name ?: continue
                if (c.isDirectory) {
                    if (!trash && (name in SKIP || name.startsWith("."))) continue
                    walk(c, if (nb.isEmpty()) name else "$nb/$name")
                } else if ((name.endsWith(".md", true) || name.endsWith(".txt", true)) && !name.startsWith(".")) {
                    if (trash || notebook == null || notebook == nb) out.add(Note(c, nb))
                }
            }
        }
        if (trash) root.findFile(TRASH)?.let { walk(it, "") } else walk(root, "")
        return out.sortedWith(compareBy<Note> { !pinned(it) }.thenByDescending { it.time })
    }

    fun read(n: Note): String = try {
        ctx.contentResolver.openInputStream(n.file.uri)?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
    } catch (_: Exception) { "" }

    fun write(n: Note, text: String) {
        ctx.contentResolver.openOutputStream(n.file.uri, "wt")?.use { it.write(text.replace("\r\n", "\n").toByteArray()) }
    }

    fun newNote(title: String, notebook: String, text: String = ""): Note? {
        val d = dir(notebook, make = true) ?: return null
        val name = Md.free(d.listFiles().mapNotNull { it.name }.toSet(), title)
        val f = d.createFile("text/markdown", name) ?: return null
        // some phones add their own ending (.md.txt): put the right name back
        if (f.name != name) f.renameTo(name)
        val n = Note(f, notebook)
        write(n, text)
        return n
    }

    fun rename(n: Note, title: String): Note {
        if (Md.safeName(title) == n.title) return n
        val parent = n.file.parentFile ?: return n
        val ext = "." + (n.file.name ?: ".md").substringAfterLast('.', "md")
        val name = Md.free(parent.listFiles().mapNotNull { it.name }.toSet(), title, ext)
        val old = n.key
        if (!n.file.renameTo(name)) return n
        val nn = Note(parent.findFile(name) ?: n.file, n.notebook)
        moveMeta(old, nn.key)
        return nn
    }

    /** copy into the other folder, then remove the old file (works for both kinds of folders) */
    private fun moveFile(n: Note, to: DocumentFile, toNotebook: String): Note? {
        val text = read(n)
        val name = Md.free(to.listFiles().mapNotNull { it.name }.toSet(), n.title, "." + (n.file.name ?: ".md").substringAfterLast('.', "md"))
        val f = to.createFile("text/markdown", name) ?: return null
        if (f.name != name) f.renameTo(name)
        val nn = Note(f, toNotebook)
        write(nn, text)
        n.file.delete()
        return nn
    }

    fun move(n: Note, notebook: String): Note {
        val d = dir(notebook, make = true) ?: return n
        val old = n.key
        val nn = moveFile(n, d, notebook) ?: return n
        moveMeta(old, nn.key)
        return nn
    }

    fun trash(n: Note) {
        val t = root.findFile(TRASH) ?: root.createDirectory(TRASH) ?: return
        val old = n.key
        moveFile(n, t, "")
        meta.remove(old); saveMeta()
    }

    fun restore(n: Note) { moveFile(n, root, "") }

    fun emptyTrash() { root.findFile(TRASH)?.delete() }
}
