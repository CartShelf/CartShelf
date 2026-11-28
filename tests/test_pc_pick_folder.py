"""pc.custom_menus.pick_folder: Windows' own folder picker (2026-11-22). No dialog is ever shown here."""
import sys
import unittest
from unittest import mock

from cartshelf.pc import custom_menus as cm


class PickFolderTests(unittest.TestCase):
    def test_none_off_windows(self):
        with mock.patch.object(cm.sys, "platform", "linux"):
            self.assertIsNone(cm.pick_folder("x"))

    def test_modern_first(self):
        with mock.patch.object(cm.sys, "platform", "win32"), \
                mock.patch.object(cm, "_pick_folder_modern", return_value=r"D:\ROMs"), \
                mock.patch.object(cm, "_pick_folder_classic") as classic:
            self.assertEqual(cm.pick_folder("Pick"), r"D:\ROMs")
        classic.assert_not_called()

    def test_cancel_is_none_without_the_fallback(self):
        with mock.patch.object(cm.sys, "platform", "win32"), \
                mock.patch.object(cm, "_pick_folder_modern", side_effect=cm._Cancelled()), \
                mock.patch.object(cm, "_pick_folder_classic") as classic:
            self.assertIsNone(cm.pick_folder("Pick"))
        classic.assert_not_called()

    def test_falls_back_to_the_classic_dialog(self):
        with mock.patch.object(cm.sys, "platform", "win32"), \
                mock.patch.object(cm, "_pick_folder_modern", side_effect=OSError("no COM")), \
                mock.patch.object(cm, "_pick_folder_classic", return_value=r"E:\Games"):
            self.assertEqual(cm.pick_folder("Pick"), r"E:\Games")

    def test_both_failing_is_none(self):
        with mock.patch.object(cm.sys, "platform", "win32"), \
                mock.patch.object(cm, "_pick_folder_modern", side_effect=OSError("a")), \
                mock.patch.object(cm, "_pick_folder_classic", side_effect=OSError("b")):
            self.assertIsNone(cm.pick_folder("Pick"))

    @unittest.skipUnless(sys.platform.startswith("win"), "Windows only")
    def test_the_real_dialog_object_is_set_to_pick_folders(self):
        """Creates Windows' FileOpenDialog, sets the options, reads them back, releases it: never shown.
        Proves the GUIDs and vtable slots are right on this Windows."""
        ctypes, wintypes, ole32, guid = cm._com()
        dialog = cm._open_folder_dialog(ctypes, ole32, guid)
        try:
            opts = ctypes.c_uint()
            hr = cm._method(ctypes, dialog, cm._GET_OPTIONS, ctypes.c_long, ctypes.POINTER(ctypes.c_uint))(
                ctypes.byref(opts))
            self.assertEqual(hr, 0)
            self.assertTrue(opts.value & cm.FOS_PICKFOLDERS)
            self.assertTrue(opts.value & cm.FOS_FORCEFILESYSTEM)
            hr = cm._method(ctypes, dialog, cm._SET_TITLE, ctypes.c_long, ctypes.c_wchar_p)("Test title")
            self.assertEqual(hr, 0)
        finally:
            cm._method(ctypes, dialog, cm._RELEASE, ctypes.c_ulong)()


if __name__ == "__main__":
    unittest.main()
