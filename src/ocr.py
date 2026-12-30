"""Yerel fiş OCR: belge kırpma, perspektif, yön, eğim ve satır konumları."""
import re
import time

import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageOps
from src.ocr_layout import group_text_rows,layout_issues

cv2.setNumThreads(2)


def paper_crop(gray):
    scale = min(1, 1200 / max(gray.shape))
    small = cv2.resize(gray,None,fx=scale,fy=scale) if scale < 1 else gray
    blurred = cv2.GaussianBlur(small,(5,5),0)
    _, binary = cv2.threshold(blurred,0,255,cv2.THRESH_BINARY+cv2.THRESH_OTSU)
    kernel = np.ones((9,9),np.uint8)
    binary = cv2.morphologyEx(binary,cv2.MORPH_OPEN,kernel)
    binary = cv2.morphologyEx(binary,cv2.MORPH_CLOSE,kernel)
    contours,_ = cv2.findContours(binary,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours,key=cv2.contourArea,reverse=True)[:5]:
        if cv2.contourArea(contour) < small.size*.20:
            continue
        if cv2.contourArea(contour) > small.size*.96:
            continue
        polygon = cv2.approxPolyDP(contour,.025*cv2.arcLength(contour,True),True)
        if len(polygon) != 4 or not cv2.isContourConvex(polygon):
            continue
        points = polygon.reshape(4,2).astype(np.float32)/scale
        sums, differences = points.sum(axis=1), np.diff(points,axis=1).ravel()
        ordered = np.array([points[np.argmin(sums)],points[np.argmin(differences)],points[np.argmax(sums)],points[np.argmax(differences)]],dtype=np.float32)
        if len(np.unique(ordered,axis=0)) != 4:
            continue
        tl,tr,br,bl = ordered
        width = int(max(np.linalg.norm(tr-tl),np.linalg.norm(br-bl)))
        height = int(max(np.linalg.norm(bl-tl),np.linalg.norm(br-tr)))
        if min(width,height) < 120:
            continue
        matrix = cv2.getPerspectiveTransform(ordered,np.array([[0,0],[width-1,0],[width-1,height-1],[0,height-1]],dtype=np.float32))
        cropped = cv2.warpPerspective(gray,matrix,(width,height),borderValue=255)
        return cv2.copyMakeBorder(cropped,20,20,20,20,cv2.BORDER_CONSTANT,value=255), True
    return gray, False


def deskew(gray):
    scale = min(1,700/max(gray.shape))
    small = cv2.resize(gray,None,fx=scale,fy=scale)
    _, ink = cv2.threshold(small,0,255,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    # Kenar gölgeleri metnin yatay izdüşümünü bastırmasın.
    border = max(2,int(min(ink.shape)*.025))
    ink[:border]=0; ink[-border:]=0; ink[:,:border]=0; ink[:,-border:]=0
    center = (ink.shape[1]/2,ink.shape[0]/2)
    best_angle,best_score = 0,0
    for angle in np.arange(-6,6.01,.5):
        rotated = cv2.warpAffine(ink,cv2.getRotationMatrix2D(center,float(angle),1),(ink.shape[1],ink.shape[0]),flags=cv2.INTER_NEAREST,borderValue=0)
        score = float(np.var(rotated.sum(axis=1)))
        if score > best_score:
            best_angle,best_score = float(angle),score
    if abs(best_angle) < .5:
        return gray, 0.0
    matrix = cv2.getRotationMatrix2D((gray.shape[1]/2,gray.shape[0]/2),best_angle,1)
    return cv2.warpAffine(gray,matrix,(gray.shape[1],gray.shape[0]),borderValue=255), best_angle


def read_words(gray, psm=6, timeout=25):
    data = pytesseract.image_to_data(gray,lang="tur+eng",config=f"--psm {psm} --dpi 300 -c preserve_interword_spaces=1",output_type=pytesseract.Output.DICT,timeout=timeout)
    words = []
    for i,text in enumerate(data["text"]):
        text = text.strip()
        conf = float(data["conf"][i])
        if text and conf >= 0:
            words.append({"text":text,"confidence":conf,"x":int(data["left"][i]),"y":int(data["top"][i]),"w":int(data["width"][i]),"h":int(data["height"][i]),
                          "source_line":[int(data[key][i]) for key in ('block_num','par_num','line_num')]})
    return words


def rows_from_words(words):
    """Ayrı OCR bloklarındaki ürün adı ve fiyatı aynı fiziksel satıra birleştir."""
    rows=group_text_rows(words)
    lines = []
    for row in rows:
        ordered=[words[index] for index in row['indices']]
        # Fiyatın sağındaki düşük güvenli zemin/gölge parçaları satırı bozmasın.
        for index,word in enumerate(ordered):
            if re.search(r"\d+[,.]{1,2}\d{2}",word["text"]):
                tail=ordered[index+1:]
                if tail and all((w["confidence"]<65 and len(w["text"])<=3 and not any(c.isdigit() for c in w["text"]) and w["text"].upper() not in {'TL','TRY','₺'}) or not any(c.isalnum() for c in w["text"]) for w in tail):
                    ordered=ordered[:index+1]
                    break
        lines.append({"text":" ".join(w["text"] for w in ordered),"confidence":round(float(np.mean([w["confidence"] for w in ordered])),1),
                      'bbox':[row[k] for k in ('x','y','w','h')],'quad':row['quad']})
    return lines


def quality(words):
    from src.receipts import parse_receipt
    lines = rows_from_words(words)
    text = "\n".join(r["text"] for r in lines)
    result = parse_receipt(text,layout_issues=layout_issues(words))
    confidence = float(np.mean([w["confidence"] for w in words])) if words else 0
    score = confidence/5 + bool(result["date"])*8 + (result["document_total_cents"] is not None)*12 + min(20,len(result["items"]))*1.0
    if result["document_total_cents"]:
        difference = abs(result["item_total_cents"]-result["document_total_cents"])/result["document_total_cents"]
        score += 18*max(0,1-difference)
    return score,text,lines,confidence


def recognize(image):
    started = time.monotonic()
    if image.width*image.height > 25_000_000:
        raise ValueError("Görsel en fazla 25 megapiksel olabilir.")
    gray = np.array(ImageOps.grayscale(ImageOps.exif_transpose(image)))
    original = gray.copy()
    gray,cropped = paper_crop(gray)
    # Yönü düşük çözünürlüklü dört okumayla belirle; OSD tahminine bağımlı değil.
    scale = min(1,1600/max(gray.shape))
    probe = cv2.resize(gray,None,fx=scale,fy=scale)
    orientations = []
    for turns in (0,1,2,3):
        words = read_words(np.ascontiguousarray(np.rot90(probe,turns)),timeout=15)
        score,*_ = quality(words)
        orientations.append((score,turns))
    _,turns = max(orientations)
    gray = np.ascontiguousarray(np.rot90(gray,turns))
    scale = min(1,1900/gray.shape[1],4800/gray.shape[0])
    if scale < 1:
        gray = cv2.resize(gray,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
    elif gray.shape[1] < 1000:
        factor = min(2,1000/gray.shape[1],(12_000_000/gray.size)**.5)
        gray = cv2.resize(gray,None,fx=factor,fy=factor,interpolation=cv2.INTER_CUBIC)
    gray,angle = deskew(gray)
    enhanced = cv2.createCLAHE(clipLimit=2.0,tileGridSize=(8,8)).apply(gray)
    binary = cv2.adaptiveThreshold(enhanced,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY,41,15)
    variants = [(enhanced,6,"contrast"),(enhanced,4,"columns"),(enhanced,11,"sparse_rows"),(binary,6,"adaptive_threshold")]
    if enhanced.shape[1] > 1000:
        variants.append((cv2.resize(enhanced,None,fx=.55,fy=.55,interpolation=cv2.INTER_AREA),6,"smaller_text"))
    candidates = []
    for pixels,psm,name in variants:
        words = read_words(pixels,psm)
        score,text,lines,confidence = quality(words)
        candidates.append({"score":score,"text":text,"lines":lines,"confidence":confidence,"variant":name,"layout_issues":layout_issues(words)})
    # Kırpma/eşikleme zayıf kontrastlı fişte alan kaybettirirse özgün görüntüyü koru.
    for raw_turns in dict.fromkeys([turns,0]):
        raw = np.ascontiguousarray(np.rot90(original,raw_turns))
        raw_scale = min(1,1900/raw.shape[1],4800/raw.shape[0])
        if raw_scale < 1:
            raw = cv2.resize(raw,None,fx=raw_scale,fy=raw_scale,interpolation=cv2.INTER_AREA)
        raw = cv2.normalize(raw,None,0,255,cv2.NORM_MINMAX)
        for psm in (6,11):
            words = read_words(raw,psm)
            score,text,lines,confidence = quality(words)
            candidates.append({"score":score,"text":text,"lines":lines,"confidence":confidence,"variant":f"original_{psm}","rotation":raw_turns*90,"layout_issues":layout_issues(words)})
    best = max(candidates,key=lambda c:c["score"])
    warnings = []
    from src.receipts import parse_receipt
    # Aynı görselde ürünleri iyi okuyan yöntem tarihi kaçırabilir. Çelişkisiz
    # tarih kanıtını diğer okumadan al; tutar/ürünleri birleştirip çoğaltma.
    dates={parse_receipt(c['text'])['date'] for c in candidates}-{None}
    if not parse_receipt(best['text'])['date'] and len(dates)==1:
        found=next(iter(dates))
        best['text']+=f"\nTARİH: {found}"
        warnings.append('Tarih farklı OCR okumalarından tamamlandı; belge tarihini kontrol edin.')
    if best["confidence"] < 65:
        warnings.append("Görüntüdeki metin düşük OCR güveniyle okundu; ürünleri ve tutarları kontrol edin.")
    return {"text":best["text"],"warnings":warnings,"ocr":{"engine":"tesseract-opencv-v2","confidence":round(best["confidence"]/100,3),"rotation":best.get("rotation",turns*90),"deskew_degrees":angle if not best["variant"].startswith("original") else 0,"perspective_corrected":cropped and not best["variant"].startswith("original"),"variant":best["variant"],"candidate_count":4+len(candidates),"seconds":round(time.monotonic()-started,2),"lines":best["lines"],"layout_issues":best['layout_issues']}}
