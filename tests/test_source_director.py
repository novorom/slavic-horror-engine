import copy
import glob
import json
import unittest
from scripts.source_director import prompt,validate,Rejected

class TestSourceDirector(unittest.TestCase):
    def setUp(self):
        with open(glob.glob('scripts/fixtures/source-*-private.json')[0],encoding='utf-8') as f:self.m=json.load(f)
        ids=[f['id'] for f in self.m['facts']]
        self.d={"status":"ready","title_es":"Ejemplo de prueba","source_kind":self.m["source"]["kind"],"source_credit":self.m["source"]["credit"],"story_bible":{"person":"a","wardrobe":"b","prop":"c","light":"d","location":"e"},
        "scenes":[{"beat":beat,"fact_ids":[ids[i] if i<4 else self.m["payoff_fact_id"]],"voice_es":voice,"visible_action":"visible action","required_objects":["lantern"],"image_prompt":"A lantern in the hands of one person stands beside a quiet forest at twilight","scale":scale,"continuity_change":"none","motion_action":"flame sways"} for i,(beat,voice,scale) in enumerate(zip(("hook","setup","complication","turn","payoff"),("La lámpara se apagó en sus manos.","Una pequeña figura espera en el bosque frente al sendero oscuro.","El viento cambia de dirección y la luz vuelve poco a poco.","En ese instante la persona mira hacia la casa y camina despacio.","Al final la figura encuentra la luz y vuelve a su casa."),("detail","wide","medium","close","wide")))],
        "metadata":{"youtube_title":"Ejemplo","youtube_description":self.m["source"]["source_url"],"tiktok_caption":"Ejemplo de prueba","instagram_caption":"Ejemplo de prueba","telegram_caption":self.m["source"]["source_url"],"ai_disclosure":"Ilustración por IA"}}
    def test_prompt(self):
        self.assertIn(self.m["source"]["source_url"],prompt(self.m))
        self.assertIn("No inventes hechos",prompt(self.m))
    def test_pass_is_not_publish(self):
        self.assertFalse(validate(self.m,self.d)["publication_allowed"])
        self.assertFalse(validate(self.m,self.d)["actual_tokenizer_verified"])
    def test_bad_fact(self):
        self.d["scenes"][1]["fact_ids"]=["UNVERIFIED"]
        with self.assertRaises(Rejected):validate(self.m,self.d)
    def test_payoff_missing(self):
        self.d["scenes"][-1]["fact_ids"]=[self.m["facts"][0]["id"]]
        with self.assertRaises(Rejected):validate(self.m,self.d)
    def test_fake_source(self):
        self.d["source_credit"]="fake"
        with self.assertRaises(Rejected):validate(self.m,self.d)
    def test_question(self):
        self.d["scenes"][2]["voice_es"]="¿Qué es esto?"
        with self.assertRaises(Rejected):validate(self.m,self.d)
    def test_prop_absent(self):
        self.d["scenes"][1]["required_objects"]=["pine tree"]
        with self.assertRaises(Rejected):validate(self.m,self.d)
    def test_metadata(self):
        self.d["metadata"]["telegram_caption"]="missing"
        with self.assertRaises(Rejected):validate(self.m,self.d)
    def test_model_cap(self):
        class Tokenizer:
            model_max_length=77
            def encode(self,*a,**kw): return list(range(78))
        with self.assertRaises(Rejected):validate(self.m,self.d,Tokenizer())
    def test_private_mode(self):
        self.m["private_only"]=False
        with self.assertRaises(Rejected):prompt(self.m)
    def test_invalid_scene_count(self):
        self.d["scenes"].pop()
        with self.assertRaises(Rejected):validate(self.m,self.d)

if __name__=="__main__":unittest.main()
