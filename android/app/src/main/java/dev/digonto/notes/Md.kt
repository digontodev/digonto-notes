package dev.digonto.notes

/** small text helpers, the same rules as the desktop app's noteskit (plain Kotlin: unit-tested) */
object Md {
    val COLOURS = listOf("", "#D8456A", "#E0662A", "#D9A100", "#1E9E7A", "#1F6FD1", "#7B3FE4", "#8A8A8A")

    /** a title that is safe as a file name on every system */
    fun safeName(title: String): String {
        var t = title.replace(Regex("[\\\\/:*?\"<>|\\u0000-\\u001f]"), " ").trim().trim('.')
        t = t.replace(Regex("\\s+"), " ")
        if (t.length > 80) t = t.substring(0, 80)
        return t.ifEmpty { "Untitled" }
    }

    /** the grey line under a title in the list */
    fun preview(title: String, body: String, n: Int = 110): String {
        var lines = body.lines().map { it.trim() }.filter { it.isNotEmpty() && !it.startsWith("![") }
        if (lines.isNotEmpty() && lines[0].trimStart('#', ' ').trim() == title) lines = lines.drop(1)
        var txt = lines.joinToString(" ") { it.replace(Regex("^[#>\\-*+\\d.\\s]+|\\[[ xX]]\\s*"), "") }
        txt = txt.replace(Regex("!\\[[^]]*]\\([^)]*\\)"), "")
        txt = txt.replace(Regex("\\[([^]]*)]\\([^)]*\\)"), "$1")
        txt = txt.replace(Regex("(\\*\\*|__|\\*|`|~~)"), "")
        txt = txt.replace(Regex("\\s+"), " ").trim()
        return if (txt.length > n) txt.substring(0, n) else txt
    }

    private val box = Regex("^(\\s*[-*+]\\s+)\\[([ xX])]")

    fun isTask(line: String) = box.containsMatchIn(line)
    fun isDone(line: String) = box.find(line)?.groupValues?.get(2)?.let { it != " " } ?: false

    /** tick / untick the checkbox on line i */
    fun toggle(body: String, i: Int): String {
        val lines = body.split('\n').toMutableList()
        if (i !in lines.indices) return body
        val m = box.find(lines[i]) ?: return body
        val mark = if (m.groupValues[2] == " ") "x" else " "
        lines[i] = lines[i].replaceRange(m.range, m.groupValues[1] + "[" + mark + "]")
        return lines.joinToString("\n")
    }

    /** how many tasks are ticked, of how many */
    fun progress(body: String): Pair<Int, Int> {
        val tasks = body.lines().filter { isTask(it) }
        return tasks.count { isDone(it) } to tasks.size
    }

    /** all words must be in the title or the text (any order, any case) */
    fun matches(title: String, body: String, words: String): Boolean {
        val w = words.lowercase().split(Regex("\\s+")).filter { it.isNotEmpty() }
        if (w.isEmpty()) return true
        val hay = (title + "\n" + body).lowercase()
        return w.all { hay.contains(it) }
    }

    /** "name.md", "name (2).md" … the first that is not taken */
    fun free(taken: Set<String>, title: String, ext: String = ".md"): String {
        val name = safeName(title)
        var f = name + ext
        var k = 2
        while (taken.any { it.equals(f, ignoreCase = true) }) { f = "$name ($k)$ext"; k++ }
        return f
    }
}
