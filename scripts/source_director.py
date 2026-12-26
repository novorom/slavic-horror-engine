"""Private, source-grounded editorial pilot; no API, rendering or publishing."""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path

MODEL_CANDIDATES = ("gemini-helium", "gemini-3.5-flash-lite")
BEATS = ("hook", "setup", "complication", "turn", "payoff")
SHOT_SCALES = {"detail", "close", "medium", "wide"}

class Rejected(ValueError): pass

def require(test, why):
    if not test: raise Rejected(why)

def text(value):
    return isinstance(value,str) and bool(value.strip())

def check_source(m):
    require(isinstance(m,dict),"manifest must be an object")
    require(m.get("project") in {"classic","folklore"},"unknown project")
    source=m.get("source",{})
    require(isinstance(source,dict),"invalid source object")
    require(source.get("kind") in {"literary_work","documented_folktale","documented_legend","original_inspired"},"source classification required")
    require(all(text(source.get(k)) for k in ("title","credit","rights_note","source_url")),"source and rights missing")
    require(source["source_url"].startswith("https://"),"source link required")
    require(m.get("private_only") is True,"private preview only")
    facts=m.get("facts")
    require(isinstance(facts,list) and len(facts)>=5,"at least five verified facts")
    require(all(isinstance(f,dict) for f in facts),"invalid fact records")
    ids=[f.get("id") for f in facts]
    require(all(text(i) for i in ids) and len(set(ids))==len(ids),"duplicate or invalid fact id")
    require(all(text(f.get("fact")) and text(f.get("location")) for f in facts),"source fact evidence missing")
    require(m.get("payoff_fact_id") in ids,"verified payoff required")
    return set(ids)

def prompt(m):
    check_source(m)
    return """Eres director de microcine cultural para público hispanohablante mundial. Devuelve SOLO JSON.
Objetivo: que la audiencia descubra la cultura a través de una acción visible, una historia fiel y un desenlace que tenga sentido. 
No inventes hechos, citas ni autores. Distingue obra literaria, relato tradicional documentado y cuento original inspirado en el folklore. Usa solo hechos con IDs del manifiesto. Si falta un vínculo causal, devuelve {\"status\":\"blocked\",\"reason\":\"...\"}. No agregues música ni citas ni violencia gráfica.
Cinco escenas: hook (0–3s: una acción concreta legible sin sonido), setup, complication, turn y payoff (la última muestra el resultado). Un cambio por plano. No unas sucesos de momentos distintos en una sola imagen ni narres otra acción que la cámara no muestra. Si una escena requiere dos sucesos, elige un arco más estrecho o usa dos subplanos explícitos conservando la duración; en este contrato de cinco planos, prioriza eliminar lo accesorio. No inventes un golpe ni una acción física para ilustrar un sentimiento. La consecuencia anunciada en la última frase debe verse literalmente, no solo el evento precedente. El objeto, rasgos, ropa, luz y lugar se mantienen salvo cambio motivado. Máximo 84 palabras narradas, español claro, 35–45s aproximados. No repitas narración ni preguntes dentro de las escenas. Un solo CTA editorial opcional fuera del vídeo. Prompts de imagen en inglés, acción visible y objetos obligatorios primero, 12–24 palabras orientativas; la longitud real se valida con el tokenizador del modelo de imagen, no se trunca. Escala: detail/close/medium/wide. El movimiento de 2–5 segundos debe describir una acción física, no confundir un zoom con vídeo.
Contrato JSON: status='ready' o blocked; title_es; source_kind; source_credit; story_bible={person,wardrobe,prop,light,location}; scenes=[{beat,fact_ids,voice_es,visible_action,required_objects,image_prompt,scale,continuity_change,motion_action}]; metadata={youtube_title,youtube_description,tiktok_caption,instagram_caption,telegram_caption,ai_disclosure}. Payoff visible y con el ID de desenlace. No afirmes que una ficción sucedió de verdad. Descripción y crédito/AI disclosure específicos, no clickbait. No inventes derechos. No publiques.
MANIFIESTO VERIFICADO:
""" + json.dumps(m,ensure_ascii=False,indent=2)

def validate(m, d, tokenizer=None):
    """Structural checks only: reviewer must verify meaning and image continuity."""
    ids=check_source(m)
    require(isinstance(d,dict),"response must be an object")
    require(d.get("status")=="ready","blocked or invalid status")
    require(d.get("source_kind")==m["source"]["kind"] and d.get("source_credit")==m["source"]["credit"],"source misattribution")
    require(text(d.get("title_es")),"title missing")
    bible=d.get("story_bible",{})
    require(all(text(bible.get(k)) for k in ("person","wardrobe","prop","light","location")),"continuity anchors missing")
    scenes=d.get("scenes",[])
    require(isinstance(scenes,list) and len(scenes)==5 and all(isinstance(x,dict) for x in scenes) and [x.get("beat") for x in scenes]==list(BEATS),"five ordered beats required")
    voices=[]
    for scene in scenes:
        refs=scene.get("fact_ids",[])
        require(isinstance(refs,list) and len(refs)>0 and all(isinstance(r,str) for r in refs) and set(refs)<=ids,"unverified fact reference")
        require(all(text(scene.get(k)) for k in ("voice_es","visible_action","image_prompt","continuity_change","motion_action")),"missing visible action")
        voice=scene["voice_es"].strip()
        require("?" not in voice and "¿" not in voice,"question inside story")
        require(voice.casefold() not in voices,"repeated narration")
        voices.append(voice.casefold())
        require(scene.get("scale") in SHOT_SCALES,"invalid shot scale")
        objects=scene.get("required_objects",[])
        require(isinstance(objects,list) and len(objects)>0 and all(text(x) for x in objects),"visible props missing")
        image=scene["image_prompt"]
        require(12<=len(image.split())<=24,"prompt outside compact range")
        require(all(x.casefold() in image.casefold() for x in objects),"required object absent from image prompt")
        if tokenizer is not None:
            cap=getattr(tokenizer,"model_max_length",0)
            require(type(cap) is int and 4<=cap<=512,"unsupported tokenizer")
            require(len(tokenizer.encode(image,add_special_tokens=True,truncation=False))<=cap,"image prompt exceeds actual encoder; revise")
    require(45<=sum(len(t.split()) for t in voices)<=84,"narration length outside pilot")
    require(4<=len(voices[0].split())<=10,"hook too long")
    require(m["payoff_fact_id"] in scenes[-1]["fact_ids"],"payoff source not referenced")
    require(len({x["scale"] for x in scenes})>=3,"shot variety missing")
    meta=d.get("metadata",{})
    require(all(text(meta.get(k)) for k in ("youtube_title","youtube_description","tiktok_caption","instagram_caption","telegram_caption","ai_disclosure")),"platform packaging missing")
    require(len(meta["youtube_title"])<=60 and len(meta["tiktok_caption"])<=180,"current pilot text length exceeded")
    require(m["source"]["source_url"] in meta["youtube_description"] and m["source"]["source_url"] in meta["telegram_caption"],"source citation missing")
    require("IA" in meta["ai_disclosure"] or "inteligencia artificial" in meta["ai_disclosure"].casefold(),"explicit AI label required")
    return {"status":"structural_pass","actual_tokenizer_verified":tokenizer is not None,"semantic_review_required":True,"publication_allowed":False}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("manifest");p.add_argument("--response")
    args=p.parse_args()
    m=json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    if args.response:
        print(json.dumps(validate(m,json.loads(Path(args.response).read_text(encoding="utf-8"))),ensure_ascii=False))
    else: print(prompt(m))

if __name__=="__main__": main()
