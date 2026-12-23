"""Working files of published work go to the Trash, and come back if it is unpublished. The Trash is a temp folder here."""
import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cc_config
import cc_db
import cc_motion
import cc_tidy as td
import clipcutter as cc

BASE = "http://127.0.0.1:5557"
DAY = 86400
BIG = b"x" * 1_100_000


class Tidy(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bin, self.shorts = self.root / "Trash", self.root / "Shorts"
        self.bin.mkdir()
        self.shorts.mkdir()
        for mod in (cc_config, cc):
            self.enterContext(patch.object(mod, "CONFIG_PATH", self.root / "config.json"))
        for mod in (cc_db, cc):
            self.enterContext(patch.object(mod, "DB_PATH", self.root / "clipcutter.db"))
        self.enterContext(patch.object(td, "APP_DIR", self.root))
        self.enterContext(patch.object(td.cc_live_shorts, "APP_DIR", self.root))  # not the copy of his own drafts
        self.enterContext(patch.object(td, "SHORTS_OUT", self.shorts))
        self.enterContext(patch.object(td, "seconds_long", lambda p: 300.0 if "short" not in Path(p).name else 12.0))
        cc_db.init_db()
        self.clock, self.is_busy, self.trash_works = 1_797_900_000.0, False, True
        self.t = td.Tidier(self.trash, cc._restore_from_trash, lambda *_: self.is_busy, now=lambda: self.clock)
        self.enterContext(patch.object(cc, "tidy", self.t))
        self.web = cc.app.test_client()

    def trash(self, path):
        if not self.trash_works:
            return None
        to = self.bin / Path(path).name
        shutil.move(path, to)
        return str(to)

    def sql(self, q, *args):
        with cc_db.with_db() as conn:
            rows = [dict(r) for r in conn.execute(q, args).fetchall()]
            conn.commit()
        return rows

    def video(self, vid="v1", stage="published", linked=""):
        folder = self.root / "roughcut" / vid / "motion"
        (folder / "uploads").mkdir(parents=True)
        for name in ("m_1a_stat_hero_ff.mp4", "m_2b_lower_third_ee.mov", "his picture.png", "uploads/m_3c_mine_dd.mp4"):
            (folder / name).write_bytes(BIG)
        (folder.parent / "audio_16k.wav").write_bytes(BIG)
        cues = [{"id": "m_1a", "rendered_path": str(folder / "m_1a_stat_hero_ff.mp4"), "render_hash": "ff", "status": "rendered"}]
        self.sql("INSERT INTO roughcut_jobs (id, video_path, video_filename, stage, motion_json) VALUES (?, '/x/775.mp4', '775 - nvda.mp4', ?, ?)",
                 vid, stage, json.dumps({"cues": cues}))
        if linked:
            self.sql("INSERT INTO producer_projects (id, ticker, title, status, roughcut_job_id) VALUES (?, 'NVDA', 'NVDA', ?, ?)", "p" + vid, linked, vid)
        return folder

    def names(self, folder):
        return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())

    def cue(self, vid="v1"):
        return json.loads(self.sql("SELECT motion_json m FROM roughcut_jobs WHERE id = ?", vid)[0]["m"])["cues"][0]

    def test_graphics_go_a_week_after_publishing_and_nothing_else(self):
        folder = self.video(stage="packaging")
        self.t.tick()
        self.sql("UPDATE roughcut_jobs SET stage = 'published'")
        self.t.tick()
        self.clock += 6 * DAY
        self.t.tick()
        self.assertEqual(self.names(self.bin), [])
        self.clock += DAY
        self.t.tick()
        self.assertEqual(self.names(self.bin), ["775 - nvda graphics (ClipCutter)/m_1a_stat_hero_ff.mp4", "775 - nvda graphics (ClipCutter)/m_2b_lower_third_ee.mov"])
        self.assertEqual(self.names(folder), ["his picture.png", "uploads/m_3c_mine_dd.mp4"])
        self.assertTrue((folder.parent / "audio_16k.wav").exists())
        self.assertEqual((self.cue()["status"], self.cue()["rendered_path"]), ("planned", ""))

    def test_unpublishing_puts_everything_back(self):
        folder = self.video(stage="packaging")
        before = self.names(folder)
        self.t.tick()
        self.sql("UPDATE roughcut_jobs SET stage = 'published'")
        self.t.tick()
        self.clock += 8 * DAY
        self.t.tick()
        self.sql("UPDATE roughcut_jobs SET stage = 'packaging'")
        self.t.tick()
        self.assertEqual(self.names(folder), before)
        self.assertEqual((self.cue()["status"], self.cue()["render_hash"]), ("rendered", "ff"))
        self.assertNotIn("trashed_render", self.cue())
        self.sql("UPDATE roughcut_jobs SET stage = 'published'")
        self.t.tick()
        self.clock += 6 * DAY
        self.t.tick()
        self.assertEqual(self.names(folder), before, "the week starts again")

    def test_emptied_trash_is_not_an_error(self):
        folder = self.video()
        self.t.move([("video", "v1")])
        shutil.rmtree(self.bin)
        self.sql("UPDATE roughcut_jobs SET stage = 'packaging'")
        self.t.tick()
        self.assertEqual(self.cue()["status"], "planned")
        self.assertEqual(self.names(folder), ["his picture.png", "uploads/m_3c_mine_dd.mp4"])

    def test_already_published_waits_for_a_yes(self):
        folder = self.video()
        self.t.tick()
        self.clock += 90 * DAY
        self.t.tick()
        self.assertEqual(self.names(self.bin), [])
        self.assertEqual([(i["kind"], i["title"], i["bytes"]) for i in self.t.ready()], [("video", "775 - nvda", 2 * len(BIG))])
        got = self.web.post("/api/system/tidy", json={"items": [{"kind": "video", "id": "v1"}, {"kind": "video", "id": "../x"}]}, base_url=BASE, headers={"Origin": BASE}).get_json()
        self.assertEqual((got["moved_bytes"], got["items"]), (2 * len(BIG), []))
        self.assertEqual(len(self.names(folder)), 2)

    def test_not_published_can_never_be_moved(self):
        folder = self.video(stage="packaging")
        self.assertEqual(self.t.move([("video", "v1")]), 0)
        self.assertEqual(len(self.names(folder)), 4)

    def test_the_planner_card_decides_when_there_is_one(self):
        self.video(stage="published", linked="cutting")
        self.assertEqual(self.t.ready(), [])
        self.sql("UPDATE producer_projects SET status = 'published'")
        self.assertEqual(len(self.t.ready()), 1)

    def test_switched_off(self):
        folder = self.video(stage="packaging")
        self.t.tick()
        self.assertFalse(self.web.post("/api/system/tidy", json={"on": False}, base_url=BASE, headers={"Origin": BASE}).get_json()["on"])
        self.sql("UPDATE roughcut_jobs SET stage = 'published'")
        self.t.tick()
        self.clock += 30 * DAY
        self.t.tick()
        self.assertEqual(len(self.names(folder)), 4)

    def test_busy_or_a_failed_trash_leaves_things_as_they_were(self):
        folder = self.video()
        before = self.names(folder.parent)
        self.is_busy = True
        self.assertEqual(self.t.move([("video", "v1")]), 0)
        self.is_busy, self.trash_works = False, False
        self.assertEqual(self.t.move([("video", "v1")]), 0)
        self.assertEqual(self.names(folder.parent), before)
        self.assertEqual(self.cue()["status"], "rendered")
        self.assertEqual(len(self.t.ready()), 1)

    def short(self, timeline="", stage="posted"):
        cache = self.root / "shorts_cache" / "sh_1"
        cache.mkdir(parents=True)
        (cache / "presenter.mov").write_bytes(BIG)
        done = self.shorts / "NVDA_a.mp4"
        for p in (done, self.shorts / "NVDA_a_clean_base_av.mp4"):
            p.write_bytes(BIG)
        done.with_suffix(".fcpxml").write_text(timeline)
        self.sql("INSERT INTO short_jobs (id, source_kind, title, lifecycle_stage, output_mp4_path) VALUES ('sh_1', 'clip', 'A', ?, ?)", stage, str(done))
        return cache, done

    def test_a_posted_short_keeps_its_finished_video(self):
        cache, done = self.short()
        self.assertEqual(self.t.move([("short", "sh_1")]), 2 * len(BIG))
        self.assertFalse(cache.exists())
        self.assertEqual(self.names(self.shorts), ["NVDA_a.fcpxml", "NVDA_a.mp4"])
        self.sql("UPDATE short_jobs SET lifecycle_stage = 'active'")
        self.t.tick()
        self.assertTrue((cache / "presenter.mov").exists())
        self.assertEqual(len(self.names(self.shorts)), 3)

    def test_a_short_keeps_what_its_timeline_uses(self):
        self.short(timeline="file:///Shorts/NVDA_a_clean_base_av.mp4")
        self.assertEqual(self.t.move([("short", "sh_1")]), len(BIG))
        self.assertEqual(len(self.names(self.shorts)), 3)

    def test_a_short_without_its_finished_video_is_left_alone(self):
        cache, done = self.short()
        done.unlink()
        self.assertEqual(self.t.ready(), [])
        self.assertTrue(cache.exists())

    def clip(self, cid, export, posted=1, raw_dir="sessions/s1/raw"):
        raw = self.root / raw_dir / f"{cid}.mp4"
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_bytes(BIG)
        done = self.root / export if export else ""
        if done:
            done.write_bytes(b"finished")
        self.sql("INSERT INTO clips (id, session_id, note, center_seconds, status, raw_file, export_file, posted) VALUES (?, 's1', ?, 1, 'exported', ?, ?, ?)",
                 cid, cid, str(raw), str(done), posted)
        return raw

    def test_a_clip_goes_only_when_its_finished_copy_is_whole(self):
        self.sql("INSERT INTO sessions (id, youtube_url) VALUES ('s1', '')")
        good = self.clip("good", "good_done.mp4")
        kept = [self.clip("none", ""), self.clip("cut", "cut_short.mp4"), self.clip("notposted", "np.mp4", posted=0),
                self.clip("elsewhere", "e.mp4", raw_dir="Recordings"), self.clip("inshort", "is.mp4")]
        self.sql("INSERT INTO short_jobs (id, source_kind, title, spec_json) VALUES ('sh_9', 'clip', 'B', ?)", json.dumps({"source_video": str(kept[-1])}))
        self.assertEqual([i["id"] for i in self.t.ready()], ["good"])
        self.assertEqual(self.t.move([("clip", c) for c in ("good", "none", "cut", "notposted", "elsewhere", "inshort")]), len(BIG))
        self.assertFalse(good.exists())
        self.assertTrue(all(k.exists() for k in kept))
        r = self.web.get("/api/clips/good/video", base_url=BASE)
        self.assertEqual((r.status_code, r.data), (200, b"finished"), "it still plays")
        r.close()

    def test_free_cache_keeps_his_uploads(self):
        folder = self.video()
        cc_motion.free_job_cache_space(folder.parent)
        self.assertEqual(self.names(folder.parent), ["motion/uploads/m_3c_mine_dd.mp4"])


if __name__ == "__main__":
    unittest.main()
