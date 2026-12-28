import type { Settings } from "@/api/types"

export type Engine = Settings["tts_provider"]
export type Voice = { id: string; name: string; gender: "f" | "m" }

const list = (gender: Voice["gender"], entries: string): Voice[] =>
  entries.split(" ").map((entry) => {
    const [id, name] = entry.split(":")
    return { id, name: name.replaceAll("_", " "), gender }
  })

const wayu = (gender: Voice["gender"], styles: string): Voice[] =>
  styles.split(" ").map((style) => ({
    id: `${gender}_${style}`,
    name: `${gender === "f" ? "Female" : "Male"}, ${style.replace("_", ", ")}`,
    gender,
  }))

/** Keep in step with api/nano_api/voices.py. */
export const VOICES: Record<Engine, Voice[]> = {
  paxa: [
    ...list(
      "f",
      "nomyen:Nom_Yen foithong:Foi_Thong sanaechan:Sanae_Chan tubtimkrob:Tub_Tim_Krob bualoi:Bua_Loi lukchup:Luk_Chup lodchong:Lod_Chong woon:Woon tomyum:Tom_Yum khanomchan:Khanom_Chan cookie:Cookie mocha:Mocha taohuay:Tao_Huay saku:Saku thongyod:Thong_Yod baitoey:Bai_Toey matum:Matum nammanao:Nam_Manao salim:Salim miangkham:Miang_Kham todmun:Tod_Mun namprik:Nam_Prik chormuang:Chor_Muang makham:Makham puifai:Pui_Fai tako:Tako",
    ),
    ...list(
      "m",
      "khanomkrok:Khanom_Krok massaman:Massaman thongek:Thong_Ek panang:Panang oliang:Oliang mooping:Moo_Ping sangkaya:Sangkaya khaoniao:Khao_Niao kaprao:Kaprao latte:Latte espresso:Espresso oolong:Oolong satay:Satay kluaytod:Kluay_Tod hormok:Hor_Mok khaotom:Khao_Tom krayasat:Krayasat khaijiao:Khai_Jiao chuchi:Chu_Chi krongkraeng:Krong_Kraeng khaolam:Khao_Lam plathu:Pla_Thu kaengphet:Kaeng_Phet kaengpa:Kaeng_Pa",
    ),
  ],
  wayu: [
    ...wayu("f", "young_warm young_bright young_clear teen_bright mid_warm mid_clear elderly_soft elderly_low"),
    ...wayu("m", "young_clear teen_bright mid_warm elderly_deep"),
  ],
}

export const voiceKey = (engine: Engine) => (engine === "wayu" ? "wayu_voice" : "paxa_voice")

/** The polite particle that goes with a voice. */
export function particleFor(engine: Engine, voice: string): Settings["particle"] {
  return VOICES[engine].find((v) => v.id === voice)?.gender === "f" ? "ค่ะ" : "ครับ"
}
