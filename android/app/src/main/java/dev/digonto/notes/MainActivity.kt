package dev.digonto.notes

import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.text.Editable
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : AppCompatActivity() {

    private lateinit var store: Store
    private lateinit var chips: LinearLayout
    private lateinit var list: LinearLayout
    private lateinit var search: EditText
    private var notebook: String? = null       // null = all notes
    private var trashView = false

    private val pickFolder = registerForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) {
            contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            Store.useTree(this, uri)
            reload()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(Dg.PAPER) }
        val bar = header(tr("Digonto Notes"), "Markdown notes you own - offline", null)
        headerAction(bar, "⋯") { menu() }
        root.addView(bar)

        val top = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(12), dp(16), dp(4)) }
        search = EditText(this).apply {
            hint = tr("Search notes")
            setSingleLine()
            setTextColor(Dg.INK)
            setPadding(dp(14), dp(10), dp(14), dp(10))
            background = GradientDrawable().apply { cornerRadius = dpf(14f); setColor(Dg.CARD); setStroke(dp(1), Dg.LINE) }
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) {}
                override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) {}
                override fun afterTextChanged(s: Editable?) { fill() }
            })
        }
        top.addView(search, LinearLayout.LayoutParams(MATCH, WRAP))
        chips = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setPadding(0, dp(10), 0, dp(4)) }
        top.addView(HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false; addView(chips) })
        root.addView(top)

        val frame = FrameLayout(this)
        val scroll = ScrollView(this)
        list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(6), dp(16), dp(96)) }
        scroll.addView(list)
        frame.addView(scroll, FrameLayout.LayoutParams(MATCH, MATCH))
        frame.addView(mainButton(tr("+  New note")) { newNote() }, FrameLayout.LayoutParams(WRAP, WRAP, Gravity.BOTTOM or Gravity.END).apply {
            setMargins(0, 0, dp(18), dp(22))
        })
        root.addView(frame, LinearLayout.LayoutParams(MATCH, 0, 1f))
        setContentView(root)
        if (savedInstanceState == null) Splash.show(this, tr("Digonto Notes"))
        handleShare(intent)
    }

    override fun onResume() {
        super.onResume()
        reload()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleShare(intent)
    }

    /** text shared from another app becomes a new note */
    private fun handleShare(i: Intent?) {
        if (i?.action != Intent.ACTION_SEND) return
        val text = i.getStringExtra(Intent.EXTRA_TEXT) ?: return
        val title = i.getStringExtra(Intent.EXTRA_SUBJECT) ?: text.lineSequence().first().take(40)
        i.action = null
        lifecycleScope.launch {
            val n = withContext(Dispatchers.IO) { Store(this@MainActivity).newNote(title, "", text) }
            if (n != null) open(n)
        }
    }

    private fun reload() {
        lifecycleScope.launch {
            store = withContext(Dispatchers.IO) { Store(this@MainActivity) }
            val nbs = withContext(Dispatchers.IO) { store.notebooks() }
            buildChips(nbs)
            fill()
        }
    }

    private fun chip(label: String, on: Boolean, click: () -> Unit) = TextView(this).apply {
        text = label
        textSize = 14f
        setPadding(dp(14), dp(7), dp(14), dp(7))
        setTextColor(if (on) Dg.DEEP else Dg.INK)
        background = if (on) GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, intArrayOf(Dg.ROSE, Dg.AMBER)).apply { cornerRadius = dpf(16f) }
                     else GradientDrawable().apply { cornerRadius = dpf(16f); setColor(Dg.CARD); setStroke(dp(1), Dg.LINE) }
        setOnClickListener { click() }
    }

    private fun buildChips(nbs: List<String>) {
        chips.removeAllViews()
        val lp = { LinearLayout.LayoutParams(WRAP, WRAP).apply { marginEnd = dp(8) } }
        chips.addView(chip(tr("All"), notebook == null && !trashView) { notebook = null; trashView = false; buildChips(nbs); fill() }, lp())
        for (nb in nbs) chips.addView(chip(nb, notebook == nb && !trashView) { notebook = nb; trashView = false; buildChips(nbs); fill() }, lp())
        chips.addView(chip(tr("+ Notebook"), false) { addNotebook() }, lp())
        chips.addView(chip(tr("Trash"), trashView) { trashView = true; buildChips(nbs); fill() }, lp())
    }

    private fun fill() {
        if (!::store.isInitialized) return
        val words = search.text.toString()
        lifecycleScope.launch {
            val items = withContext(Dispatchers.IO) {
                store.notes(notebook, trashView).map { n -> Triple(n, store.read(n), store.colour(n)) }
                    .filter { Md.matches(it.first.title, it.second, words) }
            }
            list.removeAllViews()
            if (trashView && items.isNotEmpty()) list.addView(plainButton(tr("Empty the trash")) {
                AlertDialog.Builder(this@MainActivity).setMessage(tr("Delete the notes in the trash for good?"))
                    .setPositiveButton(tr("Delete")) { _, _ -> lifecycleScope.launch { withContext(Dispatchers.IO) { store.emptyTrash() }; fill() } }
                    .setNegativeButton(tr("Cancel"), null).show()
            }.lp(MATCH, WRAP).apply { (layoutParams as LinearLayout.LayoutParams).bottomMargin = dp(10) })
            if (items.isEmpty()) {
                list.addView(TextView(this@MainActivity).apply {
                    text = when {
                        trashView -> "The trash is empty."
                        words.isNotBlank() -> "No note has these words."
                        else -> "No notes yet. Tap \"New note\".\n\nNotes are plain Markdown files - choose your Digonto Sync › Notes folder (⋯ menu) and the same notes are on your computers too."
                    }
                    textSize = 14f
                    setTextColor(Dg.SOFT)
                    setPadding(dp(4), dp(16), dp(4), 0)
                })
            }
            for ((n, body, colour) in items) list.addView(card(n, body, colour), LinearLayout.LayoutParams(MATCH, WRAP).apply { bottomMargin = dp(10) })
        }
    }

    private fun card(n: Note, body: String, colour: String): View {
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            background = GradientDrawable().apply { cornerRadius = dpf(16f); setColor(Dg.CARD); setStroke(dp(1), Dg.LINE) }
            setOnClickListener { if (trashView) restoreAsk(n) else open(n) }
        }
        row.addView(View(this).apply {
            background = GradientDrawable().apply {
                cornerRadii = floatArrayOf(dpf(16f), dpf(16f), 0f, 0f, 0f, 0f, dpf(16f), dpf(16f))
                setColor(if (colour.isEmpty()) Color.TRANSPARENT else Color.parseColor(colour))
            }
        }, LinearLayout.LayoutParams(dp(6), MATCH))
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(12), dp(12), dp(14), dp(12)) }
        col.addView(TextView(this).apply {
            text = (if (store.pinned(n) && !trashView) "📌 " else "") + n.title
            textSize = 16f
            setTextColor(Dg.INK)
            setTypeface(typeface, Typeface.BOLD)
            maxLines = 1
            ellipsize = android.text.TextUtils.TruncateAt.END
        })
        val pv = Md.preview(n.title, body)
        if (pv.isNotEmpty()) col.addView(TextView(this).apply {
            text = pv
            textSize = 13f
            setTextColor(Dg.SOFT)
            maxLines = 2
            ellipsize = android.text.TextUtils.TruncateAt.END
        })
        val (done, all) = Md.progress(body)
        val whenText = android.text.format.DateUtils.getRelativeTimeSpanString(n.time, System.currentTimeMillis(), 60_000L)
        col.addView(TextView(this).apply {
            text = listOfNotNull(n.notebook.ifEmpty { null }, if (all > 0) "☑ $done/$all" else null, whenText.toString()).joinToString(" · ")
            textSize = 12f
            setTextColor(Dg.SOFT)
            setPadding(0, dp(4), 0, 0)
        })
        row.addView(col, LinearLayout.LayoutParams(0, WRAP, 1f))
        return row
    }

    private fun open(n: Note) {
        startActivity(Intent(this, NoteActivity::class.java).putExtra("uri", n.file.uri.toString()).putExtra("notebook", n.notebook))
    }

    private fun newNote() {
        lifecycleScope.launch {
            val nb = if (trashView) "" else notebook ?: ""
            val n = withContext(Dispatchers.IO) { store.newNote("New note", nb) }
            if (n != null) open(n)
        }
    }

    private fun restoreAsk(n: Note) {
        AlertDialog.Builder(this).setTitle(n.title).setMessage(tr("Put this note back?"))
            .setPositiveButton(tr("Restore")) { _, _ -> lifecycleScope.launch { withContext(Dispatchers.IO) { store.restore(n) }; fill() } }
            .setNegativeButton(tr("Cancel"), null).show()
    }

    private fun addNotebook() {
        val e = EditText(this).apply { hint = tr("Notebook name"); setSingleLine() }
        AlertDialog.Builder(this).setTitle(tr("New notebook")).setView(e)
            .setPositiveButton(tr("Make")) { _, _ ->
                val name = e.text.toString().trim()
                if (name.isNotEmpty()) lifecycleScope.launch {
                    notebook = withContext(Dispatchers.IO) { store.addNotebook(name) }
                    trashView = false
                    reload()
                }
            }.setNegativeButton(tr("Cancel"), null).show()
    }

    private fun menu() {
        val items = arrayOf("Choose the notes folder (Digonto Sync › Notes) …", "Use the folder on this phone", "About")
        AlertDialog.Builder(this).setTitle(tr("Notes folder: ") + Store.folderName(this)).setItems(items) { _, i ->
            when (i) {
                0 -> pickFolder.launch(null)
                1 -> { Store.useTree(this, null); reload() }
                2 -> AlertDialog.Builder(this).setTitle(tr("Digonto Notes"))
                    .setMessage("Version ${packageManager.getPackageInfo(packageName, 0).versionName}\n\nEvery note is a plain Markdown file. " +
                        "Choose the same folder that Digonto Sync keeps in step with your computers, and the desktop app shows the same notes.\n\n" +
                        "No account, no internet, no tracking. digonto.dev")
                    .setPositiveButton(tr("OK"), null).show()
            }
        }.show()
    }
}
