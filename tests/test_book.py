import contextlib
from datetime import datetime
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import cv2
from PIL import Image
from tripnotes.book import main
from tripnotes.curate import cluster,similar,same_view,representative
from tripnotes.develop import finish, intact
from tripnotes.framing import estimate, apply, plan
from tripnotes.layout import aligned, cuts
from tripnotes.museum import Catalogue, fit, panorama
from tripnotes import project
from tripnotes.rolls import inventory, normalized
from zoneinfo import ZoneInfo
from tripnotes.review import flush_edges
from tripnotes import tone
from tripnotes.retime import apply_alignment
from tripnotes.vision import Upright
import numpy as np
from tripnotes.passages import track_clock, assign
from tripnotes.sequence import partition, edited, choose_cover
from tripnotes.audit import audit,metrics
from tripnotes.voice import digest, save


class Book(unittest.TestCase):
    def test_dual_roll_project_keeps_both_same_named_photos(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            project_dir=base/"published"
            for idx,roll in enumerate(("one","two")):
                folder=base/roll
                folder.mkdir()
                for j in range(3):
                    tags=Image.Exif()
                    tags[36867]=f"2026:03:12 14:0{2*j+1-idx}:00"
                    image=Image.new("RGB",(324,243),(28+idx*135,21+j*65,65))
                    image.save(folder/f"{j}.jpg",exif=tags)
            args=["book.py","--lite","--project",str(project_dir),"--photos",str(base),
                  "--roll","one","--roll","two","--zone","Europe/London","--prepare","--title","花园","--city","Garden"]
            with patch.object(sys,"argv",args),contextlib.redirect_stdout(io.StringIO()):
                main()
                self.assertFalse((project_dir/"book").exists())
                from tripnotes import sample
                sample.proof(project_dir,base/"sample",sample.numbers(["1-2","4"]))
                doc=json.loads((base/"sample/book.private.json").read_text())
                self.assertEqual([r["number"] for r in doc["photos"]],[1,2,4])
                self.assertFalse((project_dir/"work/scenes").exists())
                project.run(project_dir,"render")
                data=json.loads((project_dir/"book/book.private.json").read_text())
                self.assertEqual([r["roll"] for r in data["photos"]],["two","one"]*3)
                self.assertEqual({r["pixels"] for r in data["photos"]},{324*243})
                report=json.loads((project_dir/"book/review.private.json").read_text())
                self.assertEqual(report["images"],6)
                self.assertEqual(report["rolls"]["cameras"]["two"]["kept"],3)
                self.assertTrue(report["rolls"]["mixed_pages"])
                audit(project_dir)
                self.assertTrue((project_dir/"book/audit.html").is_file())
                self.assertNotIn(str(base),(project_dir/"book/audit.html").read_text())
                story=base/"edit.json"
                story.write_text(json.dumps(dict(theme="porto")))
                with patch("tripnotes.develop.source",side_effect=AssertionError):
                    project.run(project_dir,"reflow",story)
                new=json.loads((project_dir/"book/book.private.json").read_text())
                self.assertEqual(new["pages"][0]["design"]["heading"],"smallcaps")
                story.write_text(json.dumps({"develop":{"1":{"tone":False}}}))
                with self.assertRaisesRegex(ValueError,"Run render"):
                    project.run(project_dir,"reflow",story)
                self.assertEqual(len(list(project_dir.glob("book-*/album.pdf"))),1)
                project.run(project_dir,"clean")
                self.assertFalse((project_dir/"work").exists())
                self.assertTrue((project_dir/"book/album.pdf").is_file())
                self.assertEqual(len(list((base/"one").glob("*.jpg"))),3)
            with self.assertRaises(ValueError):
                inventory(base,[".."])
            with self.assertRaises(ValueError):
                inventory(base,["one","one"])

    def test_zone_conversion(self):
        stamp="2026-06-03T23:42:07"
        self.assertEqual(normalized(stamp,"+01:00",ZoneInfo("Europe/Madrid")),"2026-06-04T00:42:07")
        self.assertEqual(normalized(stamp,"",ZoneInfo("Europe/Madrid")),stamp)

    def test_stationary_view_respects_subject_changes(self):
        r=dict(scene=2,ratio=.75,human_share=.002)
        pair=dict(dt=35,cos=.95,mad=18,rms=29)
        self.assertTrue(same_view(r,r,pair))
        self.assertFalse(same_view(r,dict(r,human_share=.086),pair))
        self.assertFalse(same_view(r,dict(r,scene=3),pair))
        self.assertFalse(same_view(r,dict(r,ratio=1.33),pair))
        self.assertFalse(same_view(r,r,dict(pair,dt=290)))
        self.assertFalse(same_view(r,r,dict(pair,mad=55)))

    def test_portrait_burst_beats_empty_view_on_near_tie(self):
        empty=dict(quality=2.2,highlights=0,human_share=.001,sha256="scene")
        pose=dict(quality=2.15,highlights=0,human_share=.04,people=[[.55,.59,.69,.93,.89]],sha256="pose")
        rows={1:empty,2:pose,3:dict(pose,quality=2.12,sha256="next")}
        self.assertEqual(representative({1,2,3},rows),2)
        self.assertEqual(representative({1,2},rows),1)
        self.assertEqual(representative({1},rows),1)
        self.assertEqual(representative({1,2,3},dict(rows)|{1:dict(empty,quality=2.5)}),1)
        self.assertEqual(representative({1,2,3},dict(rows)|{3:dict(rows[3],people=[[0,.1,.5,.8,.95]])}),1)

    def test_a_picture_too_small_for_a_page_gives_way_to_one_with_twice_its_pixels(self):
        still=dict(quality=2.1,highlights=0,human_share=.2,sha256="still",pixels=12_000_000)
        frame=dict(quality=2.4,highlights=0,human_share=.2,sha256="frame",pixels=2_073_600)
        self.assertEqual(representative({1,2},{1:still,2:frame}),1)
        self.assertEqual(representative({1,2},{1:dict(still,pixels=4_000_000),2:frame}),2)
        self.assertEqual(representative({1,2},{1:dict(still,pixels=45_000_000),2:dict(frame,pixels=12_000_000)}),2)
        self.assertEqual(representative({1,2,3},{1:still,2:frame,3:dict(still,quality=2.3,sha256="other")}),3)
        old=dict(still,sha256="old")
        del old["pixels"]
        self.assertEqual(representative({1,2},{1:old,2:dict(old,quality=2.4)}),2)

    def test_a_proof_that_failed_is_marked_page_by_page(self):
        from reportlab.pdfgen.canvas import Canvas
        from tripnotes import pdfio
        from tripnotes.proofs import mark
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            for name,count,width in (("album.pdf",6,200),("spreads.pdf",3,400)):
                sheet=Canvas(str(out/name),pagesize=(width,300))
                for n in range(count):
                    sheet.drawString(20,40,f"sheet {n+1}")
                    sheet.showPage()
                sheet.save()
            errors=["text bounds 3","image count 6","no recording time for 录音.m4a"]
            mark(out,dict(errors=errors,pages=6,failed_pages={3:errors[:1],6:errors[1:2]}))
            def read(name):
                pdf=pdfio.open_pdf(out/name)
                try:
                    return [" ".join(pdfio.text(pdf[i]).split()) for i in range(len(pdf))]
                finally:
                    pdf.close()
            tag="Draft. The checks did not pass."
            listed=tag+" text bounds 3 image count 6 no recording time for ??.m4a"
            self.assertEqual(read("album.pdf"),["sheet 1 "+listed,"sheet 2 "+tag,"sheet 3 "+tag+" text bounds 3",
                                                "sheet 4 "+tag,"sheet 5 "+tag,"sheet 6 "+tag+" image count 6"])
            self.assertEqual(read("spreads.pdf"),["sheet 1 "+listed,"sheet 2 "+tag+" text bounds 3","sheet 3 "+tag])

    def test_cover_considers_other_scenes(self):
        photos={i:dict(number=i,scene=i) for i in range(1,4)}
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            with patch("tripnotes.sequence.cover_score",side_effect=[1.8,1.7,1.6]*2):
                self.assertEqual(choose_cover(photos,folder),1)
                np.savez(folder/"features.private.npz",**{"1":[0.,1.],"2":[1.,0.],"3":[.95,.05]})
                self.assertEqual(choose_cover(photos,folder),2)

    def test_compare_editions_by_content_and_locate_panorama(self):
        old=dict(name="image",number=1,sha256="left",file="old.jpg")
        previous=dict(photos=[old],pages=[dict(photos=[old])])
        kept=dict(name="a/image",number=1,roll="a",sha256="right",file="print.jpg")
        dropped=dict(name="b/image",number=2,roll="b",sha256="left",duplicate={"of":"a/image"})
        frame=dict(full=[0,20,800,600],number=1)
        pages=[dict(kind="cover",photos=[kept]),dict(kind="photos",opener=True,day="day",title="",
                extension=True,photos=[],frames=[frame],quotes=[]),
                dict(kind="photos",extension=True,photos=[],frames=[frame],quotes=[])]
        with tempfile.TemporaryDirectory() as tmp:
            report,_=metrics(dict(photos=[kept,dropped],story={},pages=pages),Path(tmp),previous)
        self.assertEqual(report["comparison"]["retained"],0)
        self.assertEqual(report["rolls"]["b"]["used"],0)
        self.assertEqual(report["swaps"],[dict(old=2,old_page=1,new=1,new_page=1)])
        self.assertEqual(report["panoramas"],[dict(page=2,number=1,spread=2)])

    def test_window_ignores_earlier_and_later_audio_preserving_ids(self):
        from tripnotes.passages import trip_tracks
        from tripnotes.sequence import dates
        tracks=[dict(id=i,rows=[{}],start=datetime(2024,6,i,12)) for i in (1,2,3)]
        result=trip_tracks(tracks,["2024-06-02"]*2)
        self.assertEqual(dates([],result),["2024-06-02"])
        self.assertEqual([t["id"] for t in result if t["rows"]],[2])
        self.assertTrue(tracks[0]["rows"])

    def test_one_rule_for_the_start_of_a_day(self):
        from tripnotes.days import day,inside
        from tripnotes.passages import trip_tracks
        from tripnotes.sequence import dates,day as book_day
        self.assertEqual(day(datetime(2026,6,4,2,59)).isoformat(),"2026-06-03")
        self.assertEqual(day(datetime(2026,6,4,3)).isoformat(),"2026-06-04")
        window=["2026-06-02","2026-06-03"]
        self.assertEqual([inside(t,window) for t in (datetime(2026,6,1,23,59),datetime(2026,6,2,0,30),
                                                    datetime(2026,6,4,2,30),datetime(2026,6,4,3))],[False,True,True,False])
        # A recap spoken after midnight belongs to the evening it follows, also after the last day of the trip.
        late=[dict(id=1,rows=[{}],start=datetime(2026,6,4,0,29))]
        self.assertEqual(dates([],trip_tracks(late,window)),["2026-06-03"])
        self.assertEqual(book_day(dict(time="2026-06-04T03:30:00")),"2026-06-04")
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/"camera"
            folder.mkdir()
            for name,stamp in (("a.jpg","2026:06:03 23:50:00"),("b.jpg","2026:06:04 01:10:00"),("c.jpg","2026:06:04 09:00:00")):
                tags=Image.Exif()
                tags[36867]=stamp
                Image.new("RGB",(64,48),(90,20,20)).save(folder/name,exif=tags)
            found=inventory(Path(tmp),["camera"],window=["2026-06-03","2026-06-03"])
            self.assertEqual([r["clock"] for r in found],["original","original","outlier"])

    def test_screenshot_backup_and_undated_camera(self):
        from tripnotes.curate import reserve
        photos=[dict(name="a.png",ratio=.5,number=n,file="a.jpg") for n in range(1,6)]
        photos[2].update(device="camera")
        photos[3].update(name="b.jpg",day="undated",clock="outlier",roll="camera")
        photos[4].update(name="c.jpg",day="undated",roll="phone")
        reserve(photos,dict(keep=[2]))
        self.assertEqual([r["number"] for r in photos if r.get("file")],[2,3,4])
        self.assertEqual(photos[0]["backup"],"手机截图")

    def test_clockless_frame_does_not_bridge_scenes(self):
        rows=[dict(time="2026-01-01T13:50:00",day="2026-01-01"),dict(time=None,day="2026-01-01",clock="neighbours"),
              dict(time="2026-01-01T17:22:00",day="2026-01-01")]
        cluster(rows)
        self.assertEqual([r["scene"] for r in rows],[1,1,2])

    def test_recomposed_view_is_one_photo_unless_people_change(self):
        from tripnotes.curate import same_view
        a,b=(dict(scene=3,ratio=1.5,human_share=0) for _ in range(2))
        pair=dict(dt=78,cos=.934,mad=35.8,rms=49.9,sift=.21)
        self.assertTrue(same_view(a,b,pair))
        self.assertFalse(same_view(a,b,dict(pair,cos=.90)))
        self.assertFalse(same_view(a,b,dict(pair,mad=55)))
        self.assertFalse(same_view(a,dict(b,human_share=.2),pair))

    def test_flight_does_not_split_at_every_gps_change(self):
        rows=[dict(time=f"2026-01-01T10:0{i}:00",gps=[10+i,23],topics=dict(flight=.3)) for i in range(3)]
        rows[-1]["topics"]=dict(street=.3)
        cluster(rows)
        self.assertEqual([r["scene"] for r in rows],[1,1,2])

    def test_audit_without_a_matching_photo_preserves_page_and_source(self):
        from tripnotes.audit import associations
        q=dict(track=1,first=0,stop=2,time="2026-06-01 09:05:00",text="只留原话",association="editor")
        data=dict(story=dict(chapters=[dict(quotes=[{"range":"1.1-2","with":5}])]),
                  pages=[dict(photos=[dict(number=7)],quotes=[q])])
        line=next(associations(data))
        self.assertIsNone(line["anchor"])
        self.assertEqual(line["range"],"1.1-2")
        self.assertEqual(line["page"],1)

    def test_automatic_palette_and_contrast(self):
        from tripnotes.themes import resolve,attach
        from tripnotes.palette import derive
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            Image.new("RGB",(32,32),(80,110,180)).save(root/"1.jpg")
            (root/"photos.private.json").write_text(json.dumps([dict(name="1.jpg",number=1,file="1.jpg")]))
            theme,counts=derive(root)
            self.assertEqual(counts["samples"],1)
            self.assertEqual(theme["cover"],"coast")
            photo=dict(number=1)
            seq=[{},dict(photos=[photo],chapter=1,city="A"),dict(photos=[photo],chapter=2,city="B"),{}]
            with patch("tripnotes.palette.derive",side_effect=[(theme,{}),(resolve("porto"),{})]) as derive_mock:
                attach(seq,dict(theme="auto"),root)
                self.assertEqual(derive_mock.call_count,2)
                self.assertEqual(seq[0]["design"],theme)
                self.assertEqual(seq[-1]["design"],resolve("porto"))
        pages=[{},dict(chapter=1,theme="porto"),{}]
        attach(pages,dict(theme=theme))
        self.assertNotEqual(pages[0]["design"],pages[1]["design"])
        self.assertEqual(pages[1]["design"],pages[-1]["design"])
        for spec in [dict(ink="#ffffff"),dict(interval=9),{"url":"invalid"}]:
            with self.assertRaises(ValueError):
                resolve(spec)

    def test_reflection_needs_an_image_with_matching_evidence(self):
        tracks=[dict(start=datetime(2026,2,1,20),rows=[dict(text="今天的海边很漂亮",start=5,end=7)])]
        pages=[dict(photos=[dict(number=i,time=None,topics={topic:.28})]) for i,topic in enumerate(("bridge","coast"))]
        edited(pages,dict(quotes=[dict(range="1.1-1",reflection=True)]),tracks)
        self.assertEqual(pages[1]["quotes"][0]["anchor"],1)
        edited(pages,dict(quotes=[dict(range="1.1-1",topics=["tram"])]),tracks)
        self.assertFalse(any(p["quotes"] for p in pages))

    def test_recollections_avoid_out_of_day_and_wrong_meal(self):
        from tripnotes.sequence import recollect
        track=dict(start=datetime(2026,2,2,0,17),id=1,rows=[
            dict(text="今天早餐我们第一次喝到这么好喝的咖啡，非常香。",start=10,end=16)])
        pages=[dict(photos=[dict(number=i,time=t,topics=dict(coffee=s))],quotes=[]) for i,(t,s) in enumerate([
            ("2026-02-01T21:00:00",.34),("2026-01-31T09:12:00",.36),("2026-02-01T09:22:00",.26)])]
        recollect(pages,[track],{(1,0)})
        self.assertFalse(any(p["quotes"] for p in pages))
        recollect(pages,[track])
        self.assertEqual([len(p["quotes"]) for p in pages],[0,0,1])
        self.assertEqual(pages[-1]["quotes"][0]["anchor"],2)

    def test_focal_blocks_tree_and_face_but_keeps_night(self):
        from tripnotes.museum import focal
        tree=dict(aesthetic=7,topics=dict(plants=.3))
        night=dict(aesthetic=6,topics=dict(night=.29))
        self.assertIs(focal([tree,night]),night)
        self.assertIsNone(focal([tree]))
        self.assertIsNone(focal([night,dict(tree,recurring=[0])]))

    def test_natural_curve(self):
        for value in [60,120,170,245]:
            frame=np.full((96,128,3),value,np.uint8)
            profile=tone.recipe(frame)
            lut=profile["curve"]
            self.assertGreaterEqual(min(np.diff(lut)),0)
            self.assertLessEqual(max(lut),255)
            out=tone.render(frame,profile)
            self.assertEqual(int(np.ptp(out,axis=2).max()),0)
            if value==245:
                self.assertLess(out.mean(),value)
            if value in (60,170):
                self.assertGreater(out.mean(),value)
        frame[:]=(144,117,92)
        out=tone.render(frame,tone.recipe(frame))
        self.assertGreater(int(np.ptp(out[0,0])),52)
        self.assertLess(int(np.ptp(out[0,0])),70)

    def test_level_both_directions_without_corner_fill(self):
        for angle in [3,-2.5,0]:
            im=np.full((460,640,3),245,np.uint8)
            for i in (50,120,220,330,430,550):
                cv2.line(im,(i,65),(i-round(320*np.tan(np.radians(angle))),385),(0,0,0),3)
            tilt=estimate(im)
            self.assertAlmostEqual(tilt[0],angle,delta=.2)
            params=plan(640/460,[],[],tilt)
            self.assertEqual(estimate(apply(im,params)),(0,0))
            self.assertLessEqual(params["scale"],1.1)
        self.assertEqual(estimate(np.zeros_like(im)),(0,0))

    def test_convergence_with_repeated_edges(self):
        im=np.full((540,720,3),241,np.uint8)
        for x in list(range(29,139,7))+[340,400,452,524,589,625]:
            slope=np.tan(np.radians(2.4+4.8*(x/720-.5)))
            cv2.line(im,(x+round(200*slope),70),(x-round(200*slope),470),(0,0,0),2)
        tilt=estimate(im)
        self.assertAlmostEqual(tilt[0],2.4,delta=.3)
        self.assertAlmostEqual(tilt[1],4.8,delta=.55)
        self.assertEqual(estimate(apply(im,plan(4/3,[],[],tilt))),(0,0))

    def test_zoom_and_protection(self):
        people=[[.38,.31,.54,.61,.89],[.32,0,.41,.16,.31]]
        row=dict(ratio=4/3,people=people)
        picture=Image.new("RGB",(640,480),"ivory")
        _,row["development"]=finish(picture,row,dict(level=False,tone=False,zoom=True))
        self.assertTrue(intact(row))
        self.assertGreater(row["development"]["framing"]["scale"],1.2)
        self.assertEqual(plan(4/3,people,[[.02,.1,.99,.7]],(2.,4.))["scale"],1.)
        self.assertEqual(plan(4/3,people,[],(0,0),False)["scale"],1.)
        self.assertEqual(plan(4/3,people+[people[0]],[],(0,0))["scale"],1.)

    def test_exact_gutters(self):
        ratios=(4/3,4/3,.75,1.5,.78)
        for tree in cuts(ratios):
            slots=aligned(tree,(40,42,515,695),10)
            for (x,y,w,h),r in zip(slots,ratios):
                self.assertAlmostEqual(w/h,r)
            self.assertTrue(flush_edges([(x,y,x+w,y+h) for x,y,w,h in slots],10))
        slots=panorama([dict(ratio=4/3)]*6)
        self.assertTrue(flush_edges([(x,y,x+w,y+h) for x,y,w,h in slots],10))
        self.assertFalse(flush_edges([(4,0,506,300),(0,310,250,480),(260,310,510,480)],10))

    def test_matching_facing_grids(self):
        press=Catalogue.__new__(Catalogue)
        left,right=[dict(kind="photos",chapter=1,quotes=[],photos=[
                    dict(ratio=4/3,feature=i==focus) for i in range(3)]) for focus in (0,2)]
        press.pages=[dict(kind="cover"),left,right]
        self.assertEqual(press.shared(2)[0],press.shared(3)[0])
        right["photos"][0]["ratio"]=.75
        self.assertIsNone(press.shared(2))
        right["photos"][0]["ratio"]=4/3
        right["opener"]=True
        self.assertIsNone(press.shared(3))

    def test_project_rebuild_and_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"a project"
            roll=Path(tmp)/"roll"
            roll.mkdir()
            for i in range(3):
                Image.new("RGB",(360,240),(10+i*80,15,17)).save(roll/f"{i}.jpg")
            args=["book.py","--lite","--project",str(root),"--photos",str(roll),"--title","花园","--city","Garden"]
            with patch.object(sys,"argv",args),contextlib.redirect_stdout(io.StringIO()):
                main()
                work=root/"work"
                self.assertEqual(len(list(work.glob("scenes/*/scene.private.json"))),1)
                self.assertTrue(list(work.glob("scenes/*/compare-*.jpg")))
                self.assertTrue((root/"make.command").is_file())
                bad=work/"stills"/"user-note.txt"
                bad.write_text("keep")
                with self.assertRaises(ValueError):
                    project.run(root,"clean")
                self.assertEqual(bad.read_text(),"keep")
                bad.unlink()
                project.run(root,"clean")
                project.run(root,"clean")
                self.assertFalse(work.exists())
                self.assertTrue((root/"book"/"album.pdf").is_file())
                preview=(root/"book"/"adjustments.html").read_text()
                self.assertEqual(preview.count("data:image/jpeg;base64"),3)
                self.assertNotIn(str(root),preview)
                work.symlink_to(roll,target_is_directory=True)
                with self.assertRaises(ValueError):
                    project.run(root,"make")
                work.unlink()
                project.run(root,"make")
                self.assertTrue((root/"book"/"album.pdf").is_file())
                self.assertEqual(len(list(root.glob("book-*/album.pdf"))),1)
                self.assertEqual(len(list(roll.iterdir())),3)
                (work/".tripnotes").write_text("different-owner")
                with self.assertRaises(ValueError):
                    project.run(root,"clean")
                self.assertTrue(work.is_dir())

    def test_the_fonts_of_a_book_keep_no_build_time(self):
        from tripnotes import press
        names=[]
        for moment in (0,10**9):
            with patch("fontTools.ttLib.tables._h_e_a_d.timestampNow",return_value=moment):
                press.fonts("旅行")
                names.append(press.SERIF)
        self.assertEqual(names[0],names[1])

    def test_orientation_uses_all_four_views(self):
        class Rotated:
            def run(self,_,feeds):
                self.shape=feeds["pixel_values"].shape
                return [np.eye(4)[[1,0,3,2]]]
        check=Upright.__new__(Upright)
        check.net=Rotated()
        im=Image.new("RGB",(300,400))
        im.putpixel((299,0),(255,0,0))
        fixed,meta=check(im)
        self.assertEqual(fixed.size,(400,300))
        self.assertEqual(fixed.getpixel((0,0)),(255,0,0))
        self.assertEqual(meta["ccw"],90)
        self.assertEqual(check(im,0)[0].size,im.size)
        self.assertEqual(check.net.shape,(4,3,224,224))

    def test_time_and_location_boundaries(self):
        rows=[dict(gps=gps,time=f"2025-02-09T14:{minute:02}:00") for minute,gps in
              [(1,[50,0]),(2,[50.0001,0]),(3,[50.03,0]),(4,None),(58,None)]]
        cluster(rows)
        self.assertEqual([r["scene"] for r in rows],[1,1,2,2,3])
        self.assertEqual(rows[2]["boundary"],"location")
        self.assertEqual(rows[-1]["boundary"],"time")

    def test_a_scene_splits_where_the_picture_changes_after_a_pause(self):
        from tripnotes.curate import scenes
        first,other,alike=np.array([1.,0.]),np.array([0.,1.]),np.array([.6,.8])
        def split(pause,story=None,vectors=None,minutes=(0,2,4)):
            rows=[dict(number=n,gps=[50,0],time=f"2025-02-09T14:{minute:02}:00") for n,minute in
                  enumerate((*minutes,minutes[-1]+pause,minutes[-1]+pause+2,minutes[-1]+pause+4),1)]
            cluster(rows)
            lead=len(minutes)
            scenes(rows,{n:first if n<=lead else other for n in range(1,len(rows)+1)} if vectors is None else vectors,story or {})
            return [r["scene"] for r in rows],[r.get("boundary") for r in rows]
        self.assertEqual(split(16),([1,1,1,2,2,2],["first",None,None,"picture",None,None]))
        self.assertEqual(split(6)[0],[1]*6)
        self.assertEqual(split(16,vectors={n:first if n<=3 else alike for n in range(1,7)})[0],[1]*6)
        # One photograph like those after the pause, among the three before it, keeps the scene whole.
        self.assertEqual(split(16,vectors={n:first if n in (2,3) else other for n in range(1,7)})[0],[1]*6)
        self.assertEqual(split(16,vectors={})[0],[1]*6)
        # A lone photograph before the pause, or one after it, is too little to cut on.
        self.assertEqual(split(16,minutes=(0,))[0],[1]*4)
        self.assertEqual(split(16,vectors={n:first if n<=3 else other for n in range(1,5)})[0],[1]*6)
        self.assertEqual(split(16,dict(join=[4])),([1]*6,["first"]+[None]*5))
        self.assertEqual(split(40,dict(join=[4]),{})[0],[1]*6)
        self.assertEqual(split(6,dict(split=[3]),{}),([1,1,2,2,2,2],["first",None,"story",None,None,None]))

    def test_a_group_keeps_out_turned_frames_other_people_and_stages_of_light(self):
        from tripnotes.curate import bursts
        def row(n,ratio=1.5,people=()):
            return dict(number=n,ratio=ratio,human_share=0,highlights=0,people=list(people))
        def pair(a,b,**k):
            return dict(dict(a=a,b=b,dt=3,cos=.95,sift=.3,ham=20,mad=20,rms=30,shared=0,residual=255),**k)
        self.assertEqual(bursts([row(1),row(2),row(3)],[pair(1,2),pair(2,3),pair(1,3)],{})[1],{1,2,3})
        self.assertEqual(bursts([row(1),row(2,ratio=.75)],[pair(1,2)],{})[1],{1})
        one,two=[(.1,.1,.4,.9,.9)],[(.1,.1,.4,.9,.9),(.5,.1,.8,.9,.9)]
        self.assertEqual(bursts([row(1,people=one),row(2,people=two)],[pair(1,2)],{})[1],{1})
        self.assertEqual(bursts([row(1,people=one),row(2,people=two)],[pair(1,2,cos=.97)],{})[1],{1,2})
        # Without exact times, the first and the last stage of a sunrise do not meet through the middle one.
        stages=[pair(1,2,dt=None,cos=.94,sift=0),pair(2,3,dt=None,cos=.94,sift=0),
                pair(1,3,dt=None,cos=.9,sift=0,ham=30,mad=40,rms=50)]
        found=bursts([row(1),row(2),row(3)],stages,{})
        self.assertEqual((found[1],found[3]),({1,2},{3}))
        # Poses before one background match by their points, but a group still needs close likeness.
        poses=[pair(1,2,dt=None,cos=.82),pair(2,3,dt=None,cos=.83),pair(1,3,dt=None,cos=.78)]
        found=bursts([row(1),row(2),row(3)],poses,{})
        self.assertEqual((found[1],found[2]),({1},{2,3}))
        self.assertEqual(bursts([row(1),row(2)],[pair(1,2)],{},apart={2})[1],{1})

    def test_a_photograph_a_post_shows_is_never_dropped_as_a_duplicate(self):
        from tripnotes.curate import select
        def rows():
            return [dict(number=n,name=f"p{n}.jpg",file=f"{n}.jpg",sha256=f"h{n}",time=f"2026-03-12T14:00:0{n}",
                         day="2026-03-12",ratio=1.5,human_share=0,highlights=0,quality=q,pixels=12e6) for n,q in ((1,3.),(2,1.))]
        pair=dict(a=1,b=2,dt=1,cos=.98,sift=.5,ham=3,mad=5,rms=8,shared=.99,residual=2)
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            np.savez(folder/"features.private.npz",**{"1":np.array([1.,0.]),"2":np.array([1.,0.])})
            with patch("tripnotes.curate.measurements",side_effect=lambda items,folder,shelf:[dict(pair)]):
                plain,posted=rows(),rows()
                select(plain,folder,{})
                select(posted,folder,{},{"h2"})
        self.assertEqual([("file" in r,r.get("duplicate",{}).get("of")) for r in plain],[(True,None),(False,"p1.jpg")])
        self.assertEqual([("file" in r,r.get("duplicate",{}).get("of")) for r in posted],[(False,"p2.jpg"),(True,None)])

    def test_not_every_burst_is_a_duplicate(self):
        base=dict(dt=3,ham=30,sift=0,shared=.2,mad=45,rms=55)
        self.assertTrue(similar(dict(base,cos=.92)))
        self.assertFalse(similar(dict(base,cos=.33)))
        self.assertFalse(similar(dict(base,cos=.98,dt=300)))
        self.assertFalse(similar(dict(base,cos=.77,mad=73)))
        self.assertFalse(similar(dict(base,cos=.82,sift=.3,pose_change=True)))

    def test_complete_portrait_inside_landscape_slot(self):
        x,y,w,h=fit(.75,(0,0,400,200))
        self.assertEqual((x,y,w,h),(125,0,150,200))

    def test_reject_excessively_long_asr_anchor(self):
        page={"quotes":[dict(track=1,start=1,end=410,first=0,stop=2)]}
        apply_alignment([page],[{"sha":"test"}],None)
        self.assertEqual(page["quotes"],[])
        self.assertEqual(len(page["rejected_quotes"]),1)

    def test_filename_may_repeat_date(self):
        self.assertEqual(track_clock(Path("2025-02-09_2025-02-09 14-47-57.mp3"),-60),
                         datetime(2025,2,9,13,47,57))
        self.assertIsNone(track_clock(Path("voice.mp3")))

    def test_balanced_pages_keep_every_photo(self):
        for n in range(4,78):
            rows=[dict(number=i,time=None) for i in range(n)]
            blocks=partition(rows)
            self.assertEqual(rows, sum(blocks,[]))
            self.assertEqual(len(blocks)%2,0)
            self.assertTrue(all(1<=len(b)<=5 for b in blocks))

    def test_punctuation_keeps_recognizer_marks_and_marks_every_pause(self):
        from tripnotes.passages import restore
        self.assertEqual(restore(["岸边停着几条老木船,","铁桥横在两岸中间"]),"岸边停着几条老木船，铁桥横在两岸中间。")
        self.assertEqual(restore(["太阳一点一点沉到海里","最后变成一条红线"]),"太阳一点一点沉到海里，最后变成一条红线。")
        self.assertEqual(restore(["好了,我们回去吧?"]),"好了，我们回去吧？")

        class Engine:
            outputs={"从修道院这边看过去整个老城都在对岸":"从修道院这边看，过去整个老城都在对岸。",
                     "风很大浪拍在礁石上":"风很大，浪拍在礁石上。"}

            def add_punctuation(self,text):
                return self.outputs.get(text,text+"。")
        self.assertEqual(restore(["从修道院这边看过去,整个老城都在对岸"],Engine()),"从修道院这边看过去，整个老城都在对岸。")
        self.assertEqual(restore(["风很大浪拍在礁石上"],Engine()),"风很大，浪拍在礁石上。")

    def test_only_punctuation_can_change(self):
        row={"text":"去看一看","start":0,"end":1}
        t=dict(rows=[row],start=datetime(2025,1,1))
        spec={"quotes":[{"range":"1.1-1","punctuation":"去听一听！"}]}
        with self.assertRaises(ValueError):
            edited([dict(photos=[])],spec,[t])

    def test_one_source_per_segment(self):
        t=dict(rows=[dict(text="今天第一次看到这么漂亮的花园",start=1,end=4)],
               id=1,start=datetime(2025,1,2))
        spread=[dict(kind="photos",photos=[dict(time="2025-01-02T00:01:00")]) for _ in range(2)]
        assign(spread,[t],2)
        self.assertEqual(sum(len(p["quotes"]) for p in spread),1)

    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            roll=base/"photos"
            audio=base/"中文 & sound"
            audio.mkdir()
            roll.mkdir()
            for n in range(12):
                tags=Image.Exif()
                tags[36867]=f"2025:02:09 14:{n*3:02d}:00"
                im=Image.new("RGB",(640,480),(n*19,22,85))
                im.save(roll/f"photo{n}.jpg",exif=tags)
            (roll/"repeat.jpg").write_bytes((roll/"photo0.jpg").read_bytes())
            clip=audio/"2025-02-09_2025-02-09 14-06-00.wav"
            with wave.open(str(clip),"wb") as w:
                w.setparams((1,2,8000,0,"NONE","none"))
                w.writeframes(bytes(16000*6))
            cache=base/"cache"
            save(cache,digest(clip),dict(duration=6,segments=[dict(start=1,end=5,text="今天第一次看到这么漂亮的花园")]))
            args=["book.py","--lite","--photos",str(roll),"--audio",str(audio),"--cache",str(cache),
                  "--out",str(base/"out"),"--title","花园","--city","Garden"]
            with patch.object(sys,"argv",args),contextlib.redirect_stdout(io.StringIO()):
                main()
            data=json.loads((base/"out"/"review.private.json").read_text())
            self.assertEqual(data["errors"],[])
            self.assertEqual(data["images"],12)
            self.assertEqual((data["duplicates"],data["repeated_files"]),(0,1))
            self.assertEqual(data["excerpts"],1)
            self.assertEqual(data["pages"],data["spreads"]*2)
            from tripnotes import pdfio
            for file in ("album.pdf","spreads.pdf"):
                pdf=pdfio.open_pdf(base/"out"/file)
                try:
                    self.assertIn("今天第一次看到这么漂亮的花园","".join("".join(pdfio.text(pdf[i]).split()) for i in range(len(pdf))))
                    self.assertEqual(pdf.count_attachments(),0)
                finally:
                    pdf.close()
            config=base/"out"/"rebuild.private.json"
            legacy=json.loads(config.read_text())
            legacy["embed_audio"]=True
            config.write_text(json.dumps(legacy))
            with patch.object(sys,"argv",["book.py","rebuild",str(base/"out"),str(base/"rerun")]),contextlib.redirect_stdout(io.StringIO()):
                main()
            self.assertEqual(json.loads((base/"rerun"/"review.private.json").read_text())["images"],12)
            for out in (base/"out",base/"rerun"):
                self.assertEqual({p.name for p in out.glob("*.html")},{"review.html","adjustments.html"})
                self.assertFalse((out/"reader").exists())
                self.assertNotIn("embedded",json.loads((out/"review.private.json").read_text()))
                for path in out.glob("*.html"):
                    self.assertNotRegex(path.read_text(),r"<audio|data:audio/")
            self.assertNotIn("embed_audio",json.loads((base/"rerun/rebuild.private.json").read_text()))
            with patch.object(sys,"argv",args),self.assertRaises(FileExistsError):
                main()


def test_a_spread_shows_its_pages_whatever_their_grain(tmp_path):
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from tripnotes.press import H, W, spreads
    from tripnotes.review import check_spreads
    y, x = np.mgrid[:3200, :2400]
    rings = Image.fromarray(((np.sin(np.hypot(x - 1200, y - 1600) / 2.1) > 0) * 255).astype(np.uint8)).convert("RGB")
    stripes = Image.fromarray(((x // 3) % 2 * 255).astype(np.uint8)).convert("RGB")
    pictures = [rings, Image.new("RGB", (900, 1200), (200, 180, 150)), stripes, Image.new("RGB", (900, 1200), (40, 60, 90))]
    pages = [dict(quotes=[]) for _ in pictures]

    def checked(order):
        made = canvas.Canvas(str(tmp_path / "pages.pdf"), pagesize=(W, H))
        for k in order:
            made.drawImage(ImageReader(pictures[k]), 0, 0, W, H)
            made.showPage()
        made.save()
        if list(order) == sorted(order):
            (tmp_path / "pages.pdf").replace(tmp_path / "album.pdf")
            spreads(tmp_path / "album.pdf", tmp_path / "spreads.pdf", pages)
        else:
            spreads(tmp_path / "pages.pdf", tmp_path / "spreads.pdf", pages)
        report = dict(errors=[], failed_pages={})
        check_spreads(tmp_path, pages, report)
        return report["errors"]

    # Fine rings and stripes, printed finer than a spread keeps them and sampled on two grids, stay the same pages.
    assert checked(range(4)) == []
    # Spreads that pair the pages in another order are not the book's.
    assert set(checked((1, 0, 3, 2))) == {f"paired page differs {n}" for n in (1, 2, 3, 4)}


if __name__ == "__main__":
    unittest.main()
