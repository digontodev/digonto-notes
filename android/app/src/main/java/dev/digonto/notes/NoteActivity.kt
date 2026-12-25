package dev.digonto.notes

import android.content.Intent
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.widget.CheckBox
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.documentfile.provider.DocumentFile
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** one note: write (Markdown) or read (checklists you can tick); saves by itself */
class NoteActivity : AppCompatActivity() {

    private lateinit var store: Store
    private lateinit var note: Note
    private lateinit var titleBox: EditText
    private lateinit var body: EditText
    private lateinit var reader: LinearLayout
    private lateinit var scroll: ScrollView
    private lateinit var modeBtn: TextView
    private var reading = false
    private var savedText = ""
    private var savedTitle = ""

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = Store(this)
        val uri = Uri.parse(intent.getStringExtra("uri") ?: run { finish(); return })
        val f = (if (uri.scheme == "file") DocumentFile.fromFile(java.io.File(uri.path!!)) else DocumentFile.fromSingleUri(this, uri)) ?: run { finish(); return }
        note = Note(f, intent.getStringExtra("notebook") ?: "")

        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(Dg.PAPER) }
        val bar = header(note.notebook.ifEmpty { "Notes" }, null) { finish() }
        modeBtn = headerAction(bar, tr("Read")) { toggleMode() }
        headerAction(bar, "⋯") { menu() }
        root.addView(bar)

        val tools = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setPadding(dp(12), dp(8), dp(12), dp(0)) }
        for ((label, prefix) in listOf("☐ Task" to "- [ ] ", "# Heading" to "## ", "• List" to "- ", "❝ Quote" to "> ")) {
            tools.addView(plainButton(label) { addPrefix(prefix) }.apply { textSize = 13f; setPadding(dp(10), dp(6), dp(10), dp(6)) },
                LinearLayout.LayoutParams(0, WRAP, 1f).apply { marginEnd = dp(6) })
        }
        root.addView(tools)

        scroll = ScrollView(this)
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(18), dp(10), dp(18), dp(40)) }
        titleBox = EditText(this).apply {
            textSize = 22f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Dg.INK)
            background = null
            setSingleLine()
            hint = tr("Title")
        }
        col.addView(titleBox)
        body = EditText(this).apply {
            textSize = 16f
            setTextColor(Dg.INK)
            background = null
            gravity = Gravity.TOP
            minLines = 12
            hint = tr("Write here … (Markdown: - [ ] task, ## heading, **bold**)")
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
        }
        col.addView(body, LinearLayout.LayoutParams(MATCH, WRAP))
        reader = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; visibility = View.GONE }
        col.addView(reader)
        scroll.addView(col)
        root.addView(scroll, LinearLayout.LayoutParams(MATCH, 0, 1f))
        setContentView(root)

        lifecycleScope.launch {
            val t = withContext(Dispatchers.IO) { store.read(note) }
            savedText = t
            savedTitle = note.title
            titleBox.setText(note.title)
            body.setText(t)
            // a note with tasks opens ready to tick them
            if (Md.progress(t).second > 0) toggleMode()
            else if (note.title == "New note" && t.isEmpty()) { titleBox.requestFocus(); titleBox.selectAll() }
        }
    }

    private fun addPrefix(p: String) {
        if (reading) toggleMode()
        val s = body.selectionStart.coerceAtLeast(0)
        val txt = body.text.toString()
        val lineStart = txt.lastIndexOf('\n', s - 1) + 1
        body.text.insert(lineStart, p)
        body.requestFocus()
    }

    private fun toggleMode() {
        reading = !reading
        modeBtn.text = if (reading) "Write" else "Read"
        if (reading) { render(); body.visibility = View.GONE; reader.visibility = View.VISIBLE }
        else { body.visibility = View.VISIBLE; reader.visibility = View.GONE }
    }

    /** a light Markdown view: headings, ticks you can tap, lists, quotes */
    private fun render() {
        reader.removeAllViews()
        val lines = body.text.toString().split('\n')
        lines.forEachIndexed { i, raw ->
            val line = raw.trimEnd()
            when {
                Md.isTask(line) -> reader.addView(CheckBox(this).apply {
                    text = line.replace(Regex("^\\s*[-*+]\\s+\\[[ xX]]\\s*"), "")
                    isChecked = Md.isDone(line)
                    textSize = 16f
                    setTextColor(if (isChecked) Dg.SOFT else Dg.INK)
                    paintFlags = if (isChecked) paintFlags or Paint.STRIKE_THRU_TEXT_FLAG else paintFlags and Paint.STRIKE_THRU_TEXT_FLAG.inv()
                    setOnClickListener {
                        body.setText(Md.toggle(body.text.toString(), i))
                        save()
                        render()
                    }
                })
                line.startsWith("#") -> reader.addView(TextView(this).apply {
                    val level = line.takeWhile { it == '#' }.length
                    text = line.trimStart('#').trim()
                    textSize = when (level) { 1 -> 22f; 2 -> 19f; else -> 17f }
                    setTypeface(typeface, Typeface.BOLD)
                    setTextColor(Dg.INK)
                    setPadding(0, dp(10), 0, dp(4))
                })
                line.startsWith(">") -> reader.addView(TextView(this).apply {
                    text = line.trimStart('>').trim()
                    textSize = 16f
                    setTextColor(Dg.SOFT)
                    setPadding(dp(12), dp(4), 0, dp(4))
                    background = GradientDrawable().apply { setColor(0x14C2395C) }
                })
                Regex("^\\s*([-*+]|\\d+\\.)\\s+").containsMatchIn(line) -> reader.addView(TextView(this).apply {
                    text = "•  " + line.replace(Regex("^\\s*([-*+]|\\d+\\.)\\s+"), "")
                    textSize = 16f
                    setTextColor(Dg.INK)
                    setPadding(dp(6), dp(2), 0, dp(2))
                })
                else -> reader.addView(TextView(this).apply {
                    text = line.replace(Regex("(\\*\\*|__|`|~~)"), "")
                    textSize = 16f
                    setTextColor(Dg.INK)
                    setTextIsSelectable(true)
                    setPadding(0, dp(2), 0, dp(2))
                })
            }
        }
        if (lines.all { it.isBlank() }) reader.addView(TextView(this).apply { text = tr("Empty note - tap Write."); setTextColor(Dg.SOFT) })
    }

    private fun save() {
        val text = body.text.toString()
        val title = titleBox.text.toString().trim().ifEmpty { "Untitled" }
        if (text == savedText && title == savedTitle) return
        savedText = text
        val n0 = note
        if (title != savedTitle) {
            savedTitle = title
            note = store.rename(n0, title)
        }
        store.write(note, text)
    }

    override fun onPause() {
        super.onPause()
        try { save() } catch (e: Exception) { Toast.makeText(this, "Could not save: ${e.message}", Toast.LENGTH_LONG).show() }
    }

    private fun menu() {
        save()
        val pinned = store.pinned(note)
        val items = arrayOf(if (pinned) "Unpin" else "Pin to the top", "Colour …", "Move to notebook …", "Share", "Move to trash")
        AlertDialog.Builder(this).setItems(items) { _, i ->
            when (i) {
                0 -> store.setMeta(note, pinned = !pinned)
                1 -> colours()
                2 -> moveTo()
                3 -> startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain")
                    .putExtra(Intent.EXTRA_SUBJECT, note.title).putExtra(Intent.EXTRA_TEXT, body.text.toString()), "Share"))
                4 -> { store.trash(note); finish() }
            }
        }.show()
    }

    private fun colours() {
        val names = arrayOf("None", "Rose", "Orange", "Yellow", "Green", "Blue", "Violet", "Grey")
        AlertDialog.Builder(this).setTitle(tr("Colour")).setItems(names) { _, i -> store.setMeta(note, colour = Md.COLOURS[i]) }.show()
    }

    private fun moveTo() {
        val nbs = listOf("") + store.notebooks()
        AlertDialog.Builder(this).setTitle(tr("Move to"))
            .setItems(nbs.map { it.ifEmpty { "Notes (top)" } }.toTypedArray()) { _, i ->
                note = store.move(note, nbs[i])
                Toast.makeText(this, tr("Moved"), Toast.LENGTH_SHORT).show()
            }.show()
    }
}
