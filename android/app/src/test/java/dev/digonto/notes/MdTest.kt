package dev.digonto.notes

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MdTest {
    @Test fun safeNames() {
        assertEquals("a b", Md.safeName("a/b"))
        assertEquals("Untitled", Md.safeName("..."))
        assertEquals("Shop list", Md.safeName("  Shop   list "))
    }

    @Test fun toggleTasks() {
        val t = "# Shop\n- [ ] milk\n- [x] bread"
        assertEquals("# Shop\n- [x] milk\n- [x] bread", Md.toggle(t, 1))
        assertEquals("# Shop\n- [ ] milk\n- [ ] bread", Md.toggle(t, 2))
        assertEquals(t, Md.toggle(t, 0))
        assertEquals(1 to 2, Md.progress(t))
        assertTrue(Md.isTask("  * [ ] x"))
        assertFalse(Md.isTask("- x"))
    }

    @Test fun previewDropsMarkup() {
        assertEquals("milk bread link", Md.preview("Shop", "# Shop\n- [ ] milk\n- [x] **bread**\n[link](http://x)"))
    }

    @Test fun search() {
        assertTrue(Md.matches("Shop", "milk and BREAD", "bread milk"))
        assertFalse(Md.matches("Shop", "milk", "eggs"))
    }

    @Test fun freeNames() {
        assertEquals("Note.md", Md.free(setOf(), "Note"))
        assertEquals("Note (2).md", Md.free(setOf("note.md"), "Note"))
        assertEquals("Note (3).md", Md.free(setOf("Note.md", "Note (2).md"), "Note"))
    }
}
