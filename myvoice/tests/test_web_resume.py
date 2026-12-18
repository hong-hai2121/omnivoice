"""Regression tests for Home's resume planner; no rendering or uploads run."""
from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from starlette.datastructures import FormData
from starlette.requests import Request

from myvoice.web import core

# Import routes without starting queue workers or the idle/sleep watcher.
with patch("threading.Thread.start"):
    from myvoice.web import server


OPTIONS = dict(make_video=True, make_video_doc=True, make_tiktok=True, make_short=True)


def completed_steps(**changes):
    result = dict.fromkeys(("recognize", "translate", "input", "seo", "thumbnail",
                            "audio", "video_ngang", "video_doc", "video_tiktok",
                            "video_short", "upload", "short", "facebook"), True)
    result["doc_cho_seo"] = False
    result.update(changes)
    return result


def row(episode, **changes):
    return dict(episode=str(episode), source=f"source-{episode}",
                steps=completed_steps(**changes))


class MissingStepsTests(unittest.TestCase):
    def missing(self, steps, **kwargs):
        return core.missing_steps(steps, "full", options=OPTIONS, **kwargs)

    def test_episode_126_needs_remaining_video_outputs(self):
        state = completed_steps(video_doc=False, video_tiktok=False, video_short=False,
                                upload=False, short=False, facebook=False)
        self.assertEqual(self.missing(state, upload=True), ["tts"])

    def test_each_enabled_output_can_resume_independently(self):
        for key in ("audio", "video_ngang", "video_doc", "video_tiktok", "video_short"):
            with self.subTest(output=key):
                self.assertEqual(self.missing(completed_steps(**{key: False})), ["tts"])

    def test_disabled_video_outputs_do_not_trigger_rebuild(self):
        state = completed_steps(video_ngang=False, video_doc=False,
                                video_tiktok=False, video_short=False)
        options = dict(make_video=False, make_video_doc=False, make_tiktok=False,
                       make_short=True)
        self.assertEqual(core.missing_steps(state, "full", options=options), [])

    def test_short_requires_short_option_and_a_vertical_source(self):
        # 18/12/2026: tắt TikTok thì Short cắt từ video dọc full → còn cần video dọc.
        for changes in (dict(make_tiktok=False, make_video_doc=False), dict(make_short=False)):
            with self.subTest(options=changes):
                self.assertEqual(core.missing_steps(
                    completed_steps(video_short=False), "full",
                    options={**OPTIONS, **changes}), [])

    def test_episode_127_needs_uploads_without_rebuilding(self):
        state = completed_steps(upload=False, short=False, facebook=False)
        self.assertEqual(self.missing(state, upload=True), ["upload", "facebook"])

    def test_main_upload_respects_auto_upload_setting(self):
        self.assertEqual(self.missing(completed_steps(upload=False, short=False)), [])

    def test_already_uploaded_episode_only_resumes_missing_short(self):
        self.assertEqual(self.missing(completed_steps(short=False), upload=True), ["short"])

    def test_complete_episode_has_no_work(self):
        self.assertEqual(self.missing(completed_steps(), upload=True), [])

    def test_deferred_seo_still_triggers_build(self):
        self.assertEqual(self.missing(completed_steps(doc_cho_seo=True)), ["tts"])

    def test_facebook_uses_selected_video_variant(self):
        state = completed_steps(video_doc=False, facebook=False)
        options = {**OPTIONS, "make_video_doc": False}
        self.assertEqual(core.missing_steps(state, "ngan", options=options), ["facebook"])
        self.assertEqual(core.missing_steps(state, "full", options=options), [])

    def test_short_file_is_separate_from_upload_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            state = core.folder_steps(folder, "126")
            self.assertFalse(state["video_short"])
            (folder / "short.mp4").touch()
            state = core.folder_steps(folder, "126")
            self.assertFalse(state["video_short"])      # file rỗng = cụt → chưa có (09/11/2026)
            with patch.object(core, "video_hop_le", lambda p: Path(p).is_file()):
                state = core.folder_steps(folder, "126")
            self.assertTrue(state["video_short"])
            self.assertFalse(state["short"])

    def test_table_counts_only_enabled_build_outputs_and_deferred_seo(self):
        state = completed_steps(video_doc=False, video_tiktok=False, video_short=False)
        options = {**OPTIONS, "make_video_doc": False, "make_tiktok": False}
        with patch.object(core, "load_options", return_value=options), \
                patch.object(core.gui, "load_manifest", return_value={}), \
                patch.object(core.gui, "episode_dirs", return_value=[Path("E126")]), \
                patch.object(core, "translation_pairs", return_value=([], [])), \
                patch.object(core, "folder_steps", return_value=state), \
                patch.object(core, "blank_chunks", return_value=[]), \
                patch.object(core, "red_chunks", return_value=[]):
            result = core.episode_rows()[0]
            self.assertEqual(result["done_count"], result["total_steps"])
            state["doc_cho_seo"] = True
            result = core.episode_rows()[0]
            self.assertLess(result["done_count"], result["total_steps"])


class ResumeRouteTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.rows = self.mock(core, "episode_rows", return_value=[])
        self.auto_upload = self.mock(server, "_auto_upload_wanted", return_value=True)
        self.fb_auto = self.mock(core, "facebook_auto", return_value=True)
        self.mock(core, "facebook_ban", return_value="full")
        self.mock(core, "load_options", return_value=OPTIONS)
        self.on_channel = self.mock(core, "episodes_on_channel", return_value=set())
        self.mock(core, "load_pipeline", return_value={})
        self.mock(server.steps_mod, "cleanup_tmp")
        self.mock(server.steps_mod, "_write_tts_json", return_value=("test-tts.json", ""))
        self.queue = self.mock(server.runner, "enqueue")
        self.upload = self.mock(server.steps_mod, "queue_upload")
        self.short = self.mock(server.steps_mod, "queue_short")
        self.facebook = self.mock(server.steps_mod, "queue_facebook")
        self.logs = self.mock(server, "log")

    def mock(self, target, name, **kwargs):
        return self.stack.enter_context(patch.object(target, name, **kwargs))

    def run_resume(self, selected=()):
        request = Request({"type": "http", "headers": [(b"referer", b"http://localhost/")]})
        response = server._run_resume(request, FormData([("tap", str(ep)) for ep in selected]))
        self.assertEqual(response.status_code, 303)

    def test_126_and_127_resume_with_or_without_checkbox_selection(self):
        for selected in ((), (126, 127)):
            with self.subTest(selected=selected):
                self.queue.reset_mock()
                self.upload.reset_mock()
                self.facebook.reset_mock()
                self.rows.return_value = [
                    row(127, upload=False, short=False, facebook=False),
                    row(126, video_doc=False, video_tiktok=False, video_short=False,
                        upload=False, short=False, facebook=False),
                ]
                self.run_resume(selected)
                self.queue.assert_called_once()
                title, built = self.queue.call_args.args
                # 09/11/2026: mỗi tập một việc, số tập nằm ở kwargs episodes.
                self.assertIn("Tập 126", title)
                self.assertEqual(self.queue.call_args.kwargs["episodes"], ["126"])
                argv = built[0].argv
                self.assertEqual(argv[argv.index("--steps") + 1], "tts")
                self.assertNotIn("--force", argv)
                self.assertIsNotNone(built[0].on_success)
                self.upload.assert_called_once_with("127")
                self.facebook.assert_called_once_with("127")
                self.short.assert_not_called()

    def test_unselected_old_posts_are_deferred_with_accurate_message(self):
        self.fb_auto.return_value = False
        self.rows.return_value = [row(125, short=False, facebook=False)]
        self.run_resume()
        self.queue.assert_not_called()
        self.upload.assert_not_called()
        self.short.assert_not_called()
        self.facebook.assert_not_called()
        self.assertIn("tick", self.logs.call_args.args[0])
        self.assertNotIn("✅", self.logs.call_args.args[0])

    def test_tap_da_dang_thieu_video_doc_chi_dung_bu_khi_tick(self):
        """16/12/2026: bật lại video dọc không kéo các tập đã đăng ra dựng bù; tick thì vẫn làm."""
        self.rows.return_value = [row(125, video_doc=False, facebook=False),
                                  row(126, video_doc=False, upload=False, facebook=False)]
        self.run_resume()
        self.assertEqual([c.kwargs["episodes"] for c in self.queue.call_args_list], [["126"]])
        self.queue.reset_mock()
        self.run_resume((125,))
        self.assertEqual([c.kwargs["episodes"] for c in self.queue.call_args_list], [["125"]])

    def test_selected_old_posts_use_separate_queues(self):
        self.rows.return_value = [row(125, short=False, facebook=False)]
        self.run_resume((125,))
        self.queue.assert_not_called()
        self.upload.assert_not_called()
        self.short.assert_called_once_with("125")
        self.facebook.assert_called_once_with("125")

    def test_auto_upload_off_does_not_queue_main_upload(self):
        self.auto_upload.return_value = False
        self.rows.return_value = [row(127, upload=False, short=False)]
        self.run_resume((127,))
        self.upload.assert_not_called()
        self.queue.assert_not_called()

    def test_channel_cache_prevents_reupload(self):
        self.on_channel.return_value = {127}
        self.rows.return_value = [row(127, upload=False, short=False)]
        self.run_resume((127,))
        self.upload.assert_not_called()

    def test_127_already_on_channel_resumes_facebook_without_selection(self):
        self.on_channel.return_value = {127}
        self.rows.return_value = [row(127, upload=False, short=False, facebook=False)]
        self.run_resume()
        self.upload.assert_not_called()
        self.queue.assert_not_called()
        self.facebook.assert_called_once_with("127")

    def test_auto_facebook_does_not_implicitly_resume_old_shorts(self):
        self.rows.return_value = [row(125, short=False, facebook=False)]
        self.run_resume()
        self.facebook.assert_called_once_with("125")
        self.short.assert_not_called()

    def test_auto_facebook_off_is_respected_for_unselected_upload(self):
        self.fb_auto.return_value = False
        self.rows.return_value = [row(127, upload=False, short=False, facebook=False)]
        self.run_resume()
        self.upload.assert_called_once_with("127")
        self.facebook.assert_not_called()

    def test_missing_source_is_not_reported_as_complete(self):
        self.rows.return_value = [{**row(126, recognize=False), "source": ""}]
        self.run_resume((126,))
        self.queue.assert_not_called()
        self.assertIn("chưa xếp chạy được", self.logs.call_args.args[0])

    def test_invalid_tts_settings_are_not_reported_as_complete(self):
        self.rows.return_value = [row(126, video_doc=False)]
        self.mock(server.steps_mod, "_write_tts_json", return_value=("", "Thiếu giọng mẫu"))
        self.run_resume((126,))
        self.queue.assert_not_called()
        self.assertIn("chưa xếp chạy được", self.logs.call_args.args[0])

    def test_unknown_selection_is_not_reported_as_complete(self):
        self.run_resume((999,))
        self.queue.assert_not_called()
        self.assertIn("Không tìm thấy", self.logs.call_args.args[0])

    def test_each_episode_runs_to_completion_in_order(self):
        """09/11/2026: MỌI cách dịch → mỗi tập một việc trọn bước, tập nhỏ trước; link
        Bilibili thì có bước tải và một việc đóng Bili23 ở cuối."""
        self.mock(core, "load_pipeline", return_value={"gemini_backend": "cli"})
        self.rows.return_value = [
            {**row(127, recognize=False, translate=False, input=False, seo=False,
                   thumbnail=False, audio=False, video_ngang=False, video_doc=False),
             "source": "https://www.bilibili.com/video/BV1x"},
            row(126, seo=False, video_doc=False),
        ]
        self.run_resume()
        jobs = [call for call in self.queue.call_args_list]
        self.assertEqual(len(jobs), 3)
        t126, (s126,) = jobs[0].args
        t127, (s127,) = jobs[1].args
        self.assertIn("Tập 126", t126)
        self.assertIn("Tập 127", t127)
        self.assertEqual(s126.argv[s126.argv.index("--steps") + 1], "seo,tts")
        self.assertEqual(s127.argv[s127.argv.index("--steps") + 1],
                         "tai,recognize,translate,input,seo,thumbnail,tts")
        self.assertNotIn("--require", s127.argv)
        self.assertIsNotNone(s126.on_success)
        self.assertEqual(jobs[0].kwargs["episodes"], ["126"])
        t_dong, (s_dong,) = jobs[2].args
        self.assertIn("Bili23", t_dong)
        self.assertEqual(s_dong.argv[-1], "--dong-app")
        self.assertTrue(jobs[2].kwargs["light"])

    def test_without_links_does_not_close_bili23(self):
        self.mock(core, "load_pipeline", return_value={"gemini_backend": "firefox"})
        self.rows.return_value = [row(126, seo=False)]
        self.run_resume()
        self.assertEqual(self.queue.call_count, 1)
        self.assertIn("Tập 126", self.queue.call_args.args[0])

    def test_extension_backend_is_sequential_too(self):
        """09/11/2026: trước đây extension xếp 4 đợt (gom lượt cần màn hình sáng); nay driver
        extension tự đánh thức màn hình nên cũng tuần tự từng tập như mọi cách dịch."""
        self.mock(core, "load_pipeline", return_value={"gemini_backend": "extension"})
        self.rows.return_value = [row(ep, seo=False, video_doc=False) for ep in (127, 126)]
        self.run_resume()
        jobs = self.queue.call_args_list
        self.assertEqual([c.args[0].split(" · ")[0] for c in jobs], ["⏩ Tập 126", "⏩ Tập 127"])
        self.assertEqual([c.kwargs["episodes"] for c in jobs], [["126"], ["127"]])
        for c in jobs:
            (built,) = c.args[1]
            self.assertEqual(built.argv[built.argv.index("--steps") + 1], "seo,tts")
            self.assertNotIn("--require", built.argv)
            self.assertFalse(built.continue_on_fail)     # tập hỏng → runner dừng tập đó
            self.assertIsNotNone(built.on_success)       # dựng xong → nối đăng của tập đó
        self.assertFalse(any("đợt" in c.args[0] for c in jobs))

    def test_close_bili23_after_last_episode_and_moves_old_close_job(self):
        """Link Bilibili: việc đóng Bili23 nằm SAU tập cuối cùng (giữa các tập còn cần app);
        việc đóng cũ còn chờ trong hàng đợi thì bị bỏ để xếp lại ở cuối."""
        self.mock(core, "load_pipeline", return_value={"gemini_backend": "extension"})
        remove = self.mock(server.runner, "remove", return_value=True)
        self.mock(server.runner, "state", return_value={"pending": [
            {"id": 7, "title": server.steps_mod.DONG_BILI23_TITLE},
            {"id": 8, "title": "⏩ Tập 125 · Tạo giọng + video"}]})
        self.rows.return_value = [
            {**row(127, recognize=False, translate=False, input=False, seo=False,
                   thumbnail=False, video_doc=False),
             "source": "https://www.bilibili.com/video/BV1x"},
            row(126, seo=False, video_doc=False),
        ]
        self.run_resume()
        titles = [call.args[0] for call in self.queue.call_args_list]
        self.assertEqual([t.split(" · ")[0] for t in titles],
                         ["⏩ Tập 126", "⏩ Tập 127", server.steps_mod.DONG_BILI23_TITLE])
        (s127,) = self.queue.call_args_list[1].args[1]
        self.assertEqual(s127.argv[s127.argv.index("--steps") + 1],
                         "tai,recognize,translate,input,seo,thumbnail,tts")
        self.assertTrue(self.queue.call_args_list[2].kwargs["light"])
        remove.assert_called_once_with(7)

    def test_no_close_job_without_links(self):
        self.mock(core, "load_pipeline", return_value={"gemini_backend": "extension"})
        self.rows.return_value = [row(126, recognize=False, translate=False, input=False,
                                      seo=False, thumbnail=False, video_doc=False)]
        self.run_resume()
        titles = [call.args[0] for call in self.queue.call_args_list]
        self.assertNotIn(server.steps_mod.DONG_BILI23_TITLE, titles)
        self.assertEqual(len(titles), 1)        # một tập = một việc (nguồn là file → không tải)
        (built,) = self.queue.call_args_list[0].args[1]
        self.assertEqual(built.argv[built.argv.index("--steps") + 1],
                         "recognize,translate,input,seo,thumbnail,tts")

    def test_built_episode_waiting_upload_is_queued_in_upload_queue_only(self):
        """Tập đã dựng đủ (video DÙNG ĐƯỢC) mà chưa đăng → chỉ vào hàng đợi đăng, không
        có việc dựng nào trong hàng đợi chính."""
        self.rows.return_value = [row(126, upload=False, facebook=False)]
        self.run_resume()
        self.queue.assert_not_called()
        self.upload.assert_called_once_with("126")
        self.facebook.assert_called_once_with("126")


class TaiTruocTests(unittest.TestCase):
    """Bốn chế độ của _run_resume(che=…) (09/12/2026, user: "⏬ sẽ không chạy; thêm nút nạp link
    local chưa chạy, đợi chỉnh xong có nút chạy mới chạy; ⏩ chỉ sáng khi dùng video gốc có sẵn
    của máy"). Dùng lại bộ mock của ResumeRouteTests nhưng KHÔNG kế thừa lớp — kẻo chạy lại cả
    các bài ⏩ với chế độ khác."""
    setUp = ResumeRouteTests.setUp
    mock = ResumeRouteTests.mock

    def run_resume(self, che, selected=(), sources=""):
        request = Request({"type": "http", "headers": [(b"referer", b"http://localhost/")]})
        form = FormData([("tap", str(ep)) for ep in selected] + ([("sources", sources)] if sources else []))
        response = server._run_resume(request, form, che=che)
        self.assertEqual(response.status_code, 303)

    def _rows(self):
        return [
            {**row(128, recognize=False, translate=False, input=False, seo=False,
                   thumbnail=False, audio=False, video_ngang=False, video_doc=False),
             "source": "https://www.bilibili.com/video/BV1y"},
            {**row(127, recognize=False, translate=False, input=False, seo=False,
                   thumbnail=False, audio=False, video_ngang=False, video_doc=False),
             "source": "https://www.bilibili.com/video/BV1x"},
            row(126, seo=False, video_doc=False),            # nguồn file → không có việc tải
        ]

    def _steps_of(self, call):
        (s,) = call.args[1]
        return s.argv[s.argv.index("--steps") + 1]

    def _titles(self):
        return [c.args[0].split(" · ")[0] for c in self.queue.call_args_list]

    def test_tai_chi_tai_khong_xep_viec_chay(self):
        """⏬: mỗi tập có link một việc tải + đóng Bili23 — KHÔNG có việc ⏩/▶ Tập N phía sau."""
        self.mock(core, "load_pipeline", return_value={"gemini_backend": "extension"})
        self.rows.return_value = self._rows()
        self.run_resume("tai")
        jobs = self.queue.call_args_list
        self.assertEqual(self._titles(), ["⏬ Tải tập 127", "⏬ Tải tập 128", server.steps_mod.DONG_BILI23_TITLE])
        for c, ep in zip(jobs[:2], ("127", "128")):
            self.assertEqual(self._steps_of(c), "tai")
            self.assertEqual(c.kwargs["episodes"], [ep])
            (s,) = c.args[1]
            self.assertIsNone(s.on_fail)             # không còn việc phía sau để bỏ
            self.assertIn(76, s.pause_codes)
            self.assertIn(75, s.pause_codes)
        self.assertTrue(jobs[2].kwargs["light"])
        self.assertTrue(any("CHỈ TẢI" in str(c.args[0]) for c in self.logs.call_args_list))

    def test_tai_khong_co_link_thi_khong_xep_gi(self):
        self.mock(core, "load_pipeline", return_value={"gemini_backend": "extension"})
        self.rows.return_value = [row(126, recognize=False, translate=False, input=False,
                                      seo=False, thumbnail=False, video_doc=False)]
        self.run_resume("tai")
        self.assertEqual(self._titles(), [])
        self.assertTrue(any("Không có tập nào cần tải" in str(c.args[0]) for c in self.logs.call_args_list))

    def test_da_nap_chay_tung_tap_bo_qua_o_nguon(self):
        """▶: như ⏩ cũ — tập có link chưa tải thì bước tai đứng đầu việc; ô Nguồn KHÔNG được nạp."""
        self.mock(core, "load_pipeline", return_value={"gemini_backend": "extension"})
        nap = self.mock(core, "register_sources", return_value=[])
        self.rows.return_value = self._rows()
        self.run_resume("da_nap", sources="https://www.bilibili.com/video/BV1z")
        nap.assert_not_called()
        self.assertEqual(self._titles(), ["⏩ Tập 126", "⏩ Tập 127", "⏩ Tập 128", server.steps_mod.DONG_BILI23_TITLE])
        self.assertEqual(self._steps_of(self.queue.call_args_list[0]), "seo,tts")
        self.assertEqual(self._steps_of(self.queue.call_args_list[1]), "tai,recognize,translate,input,seo,thumbnail,tts")
        self.assertTrue(any("▶ chạy TUẦN TỰ" in str(c.args[0]) for c in self.logs.call_args_list))

    def test_chay_tu_choi_khi_o_nguon_co_link(self):
        """⏩ chỉ cho video có sẵn trên máy: ô có link → không nạp, không xếp, chỉ đường ⏬."""
        self.mock(core, "load_pipeline", return_value={"gemini_backend": "extension"})
        nap = self.mock(core, "register_sources", return_value=[])
        self.rows.return_value = self._rows()
        self.run_resume("chay", sources="D:\\clip\\a.mp4\nhttps://www.bilibili.com/video/BV1z")
        nap.assert_not_called()
        self.assertEqual(self._titles(), [])
        self.assertTrue(any("chỉ dành cho video CÓ SẴN" in str(c.args[0]) for c in self.logs.call_args_list))

    def test_tap_ngoai_4_nhom_bi_bo_qua_tru_khi_tat_loc(self):
        """15/12/2026: AI đọc đoạn 1 xếp tập 127 ngoài nhóm → ⏩ không xếp; tắt ô 🚦 thì vẫn chạy."""
        rows = self._rows()
        next(r for r in rows if r["episode"] == "127")["ngoai_nhom"] = "chuyện công sở"
        self.rows.return_value = rows
        self.mock(core, "load_pipeline", return_value={"gemini_backend": "extension"})
        self.run_resume("da_nap")
        self.assertEqual(self._titles(), ["⏩ Tập 126", "⏩ Tập 128", server.steps_mod.DONG_BILI23_TITLE])
        self.assertTrue(any("không được duyệt" in str(c.args[0]) for c in self.logs.call_args_list))
        self.mock(core, "load_pipeline", return_value={"gemini_backend": "extension", "loc_the_loai": False})
        self.queue.reset_mock()
        self.run_resume("da_nap")
        self.assertIn("⏩ Tập 127", self._titles())

    def test_nap_chi_ghi_bang_khong_xep_viec(self):
        self.mock(core, "load_pipeline", return_value={"gemini_backend": "extension"})
        self.mock(core, "remember_sources")
        self.mock(core, "drop_from_src_draft")
        self.mock(core.gui, "load_manifest", return_value={"https://www.bilibili.com/video/BV1z": {}})
        self.mock(core.gui, "norm_source", side_effect=lambda s: s)
        nap = self.mock(core, "register_sources",
                        return_value=[("https://www.bilibili.com/video/BV1z", "129", True)])
        self.rows.return_value = self._rows()
        self.run_resume("nap", sources="https://www.bilibili.com/video/BV1z")
        nap.assert_called_once()
        self.assertEqual(self._titles(), [])
        self.assertTrue(any("CHƯA chạy gì" in str(c.args[0]) and "1 link cần ⏬" in str(c.args[0])
                            for c in self.logs.call_args_list))


class QueuePostDedupeTests(unittest.TestCase):
    """09/11/2026: không xếp trùng việc đăng/lên lịch cho tập đã có việc trong hàng đợi đó
    (06/11: bấm ⏩ lúc tập 164 đang đăng → xếp đăng lần hai, rớt mã 77)."""

    def _runner(self, queued):
        from unittest.mock import MagicMock
        r = MagicMock()
        r.queued_episodes.return_value = set(queued)
        return r

    def test_upload_khong_xep_trung(self):
        steps_mod = server.steps_mod
        with patch.object(steps_mod, "upload_runner", self._runner({"126"})) as up, \
                patch.object(steps_mod, "log"):
            steps_mod.queue_upload("126")
            up.enqueue.assert_not_called()
        with patch.object(steps_mod, "upload_runner", self._runner(set())) as up, \
                patch.object(steps_mod, "upload_steps", return_value=["b"]):
            steps_mod.queue_upload("126")
            up.enqueue.assert_called_once()
            self.assertEqual(up.enqueue.call_args.kwargs["episodes"], ["126"])

    def test_facebook_khong_xep_trung(self):
        steps_mod = server.steps_mod
        with patch.object(steps_mod, "fb_runner", self._runner({"126"})) as fb, \
                patch.object(steps_mod, "log"):
            steps_mod.queue_facebook("126")
            fb.enqueue.assert_not_called()
        with patch.object(steps_mod, "fb_runner", self._runner(set())) as fb, \
                patch.object(steps_mod, "facebook_steps", return_value=["b"]):
            steps_mod.queue_facebook("126")
            fb.enqueue.assert_called_once()
            self.assertEqual(fb.enqueue.call_args.kwargs["episodes"], ["126"])


if __name__ == "__main__":
    unittest.main()
