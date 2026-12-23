import unittest
from scripts.rebuild_identity import same_recording

class RecordingIdentityTests(unittest.TestCase):
    def base(self):
        return {"title":"So What","composition_key":"so what","artist":"Miles Davis",
            "recording_date":"1959-03-02","duration_ms":550000,"recording_mbid":None,"isrcs":[],
            "personnel":[{"name":"Miles Davis","mbid":"m1","instruments":["trumpet"]},
                         {"name":"Jimmy Cobb","mbid":"m2","instruments":["drums"]}]}
    def test_same_mbid_is_authoritative(self):
        a,b=self.base(),self.base();a["recording_mbid"]=b["recording_mbid"]="same"
        self.assertTrue(same_recording(a,b)[0])
    def test_strict_near_duration_match(self):
        a,b=self.base(),self.base();b["duration_ms"]+=2000
        self.assertTrue(same_recording(a,b)[0])
    def test_duration_alone_does_not_merge(self):
        a,b=self.base(),self.base();b["personnel"]=[]
        self.assertFalse(same_recording(a,b)[0])
    def test_different_take_never_merges(self):
        a,b=self.base(),self.base();b["title"]="So What (Take 2)"
        self.assertFalse(same_recording(a,b)[0])
    def test_shared_isrc_is_authoritative(self):
        a,b=self.base(),self.base();a["isrcs"]=["USABC123"];b["isrcs"]=["USABC123"]
        self.assertTrue(same_recording(a,b)[0])
    def test_unknown_recording_date_does_not_authorize_merge(self):
        a,b=self.base(),self.base();a["recording_date"]=b["recording_date"]="not found yet"
        self.assertFalse(same_recording(a,b)[0])
    def test_alternate_take_without_number_stays_separate_from_original(self):
        a,b=self.base(),self.base();a["title"]="So What (alternate take)"
        self.assertFalse(same_recording(a,b)[0])
    def test_same_alternate_take_with_different_mix_label_can_merge(self):
        a,b=self.base(),self.base()
        a["title"]="Flamenco Sketches (alternate take)"
        b["title"]="Flamenco Sketches (alternate take, 5.0 mix)"
        a["composition_key"]=b["composition_key"]="flamenco sketches"
        a["recording_date"]=b["recording_date"]="1959-04-22"
        a["artist"]=b["artist"]="Miles Davis"
        a["personnel"]=b["personnel"]=[{"name":"Miles Davis","instruments":["trumpet"]}]
        a["duration_ms"]=b["duration_ms"]=100000
        self.assertTrue(same_recording(a,b)[0])

if __name__=="__main__": unittest.main()
