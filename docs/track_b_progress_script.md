# Track B (JawTrack) progress script — for presenting to the dental professor

> Updated 2026-06-26 | Team 4 | CP-2026-A4
> Written as a plain-language narrative, avoiding jargon — ready to speak or adapt into slides
> Approximate time: 8–12 minutes

---

## Short summary (if you have 30 seconds)

"The goal of this project is to **track jaw motion as a 3D animation** from an iPhone video
combined with the patient's dental scan file — producing a result similar to a Modjaw or MetiSmile machine, but with far more accessible hardware.
We have now **completed the software for all 3 approaches**, and only one step remains: **collecting real clinic data**
to test and measure accuracy."

---

## 1. Opening — what this is for (in everyday language)

- Today, measuring how a patient's jaw **opens–closes, protrudes, and slides left–right** requires an expensive specialized machine
- Our goal is to get the same result using only an **iPhone with a depth camera** (the same one that scans your face to unlock the phone) plus a **3D dental scan file** that the clinic already has
- The final output is a **3D animation of the jaw motion** you can rotate and inspect
- Roughly how it works: we know the tooth shapes from the scan file → then when we shoot a video of the patient moving their jaw, the software **computes how the upper and lower teeth move relative to each other at each moment**

---

## 2. Overview — why there are 3 approaches

We designed **3 variants** because each has different pros and cons, so we built them for comparison:

| Approach | In simple terms | Strength |
|---|---|---|
| **Approach 1** | Attach **small reference dots on the tooth surface** and have the software follow them | straightforward, accurate |
| **Approach 2** | Attach the reference dots on a **removable device** (like an occlusal splint) instead of directly on the teeth | doesn't touch the patient's teeth, easy to put on/take off |
| **Approach 3** | **Attach nothing at all** — use the tooth shapes themselves as the reference | most convenient, nothing to prepare |

> An analogy: it's like putting "dot stickers" on an object you want to track (approaches 1–2)
> versus recognizing the object from "its own shape" without any sticker (approach 3)

---

## 3. What's done (Done)

### Approach 1 — reference dots on the teeth
- Wrote software that **reads the dental scan file and finds the reference-dot positions automatically** — no manual pointing
- Tried several ways to "look for" the dots to find the best method — the current best finds **all 4 dots on the upper teeth**, accurate to **under one millimeter**
- Computes the jaw motion and **displays it as a rotatable 3D animation**
- Bundled every step into **one command** (drop in the files → get the animation out)
- **Problem found with the real file:** the lower teeth in the first scan set have **degraded surface colour**, so the software only sees 2 of the 4 reference dots, which isn't enough (the lower jaw is the moving part and needs at least 3 dots) → **the lower teeth must be rescanned**

### Approach 2 — reference dots on a removable device
- Chose reference dots that are **"self-coded"** (each has a unique pattern), so the software immediately knows which dot is which — solving the confusion that could arise in approach 1
- Made it possible to compute the motion **from an ordinary video**, without needing the depth camera
- Wrote a way to **convert the result back into the patient's dental coordinate system** for further dental use
- Wrote a **device manufacturing spec document** ready to hand to the production team

### Approach 3 — attach nothing
- Wrote software that uses the **tooth shape directly**, comparing against the depth image at each moment to compute the motion
- **Key advantage:** because it uses "shape" not "surface colour", it **doesn't hit the degraded-lower-teeth-colour problem** of approach 1 — it can use the existing scan file as-is

> **A point to emphasize to the professor:** all **3 approaches are now written and verified for correctness**.
> We wrote **77 automated tests** to keep confirming that every part of the computation works correctly.
> What remains for all 3 approaches is the same: **real clinic data is needed.**

---

## 4. What's in progress (In Progress)

**Designing a new "3D-printed" reference marker**

- The first reference dots were **flat (like stickers)** with only colour — when the surface colour in the scan degrades, the dots vanish — the root cause of the lower-teeth problem
- New idea: print the reference dots as **small raised domes** with a 3D printer (in intraoral-safe resin)
- Advantage: because they are a **clearly raised shape**, the software can see them by "shape" without relying on colour → **solves the lower-teeth problem that forced a rescan**
- We also designed **each dome to be slightly different in size**, using "size" to indicate which dot it is — helping the software separate upper/lower teeth and each position by itself
- We **wrote the software to detect these domes in advance** (already passed on simulated data) and wrote the **printing spec document**
- **Status:** waiting to **print the real ones** for testing — we intend to finish this before data collection so we can capture it all together

> Requesting the professor's input: the appropriate dome size/thickness that won't disturb occlusion, a safe and removable attachment method on the teeth, and an intraoral-safe resin material

---

## 5. What's next (Next)

1. **Collect real clinic data (the most important step now)** — we've made a detailed list of what to collect, following the principle of **"collect everything in one round"**:
   - **Rescan the teeth with the reference dots attached**, both upper and lower (emphasizing that the lower shows all dots)
   - **iPhone video of the patient moving the jaw** (open-close / protrude / slide left-right)
   - **A bite scan** as the starting-position reference
   > A money-saving tidbit: a single "dots-on-teeth" video serves both approach 1 and approach 3, and can even **compare the accuracy of the two approaches** on the same clip
2. **Test the real 3D-printed reference markers** against a real scan file
3. **Test with multiple volunteers (target ≥10 people)** to measure accuracy against the goal (error within half a millimeter, at least 30 frames per second)

---

## 6. Limitations, stated plainly (for transparency)

- Right now everything is tested with **simulated data and 1 real scan set** — **we've never run the full process on a real video** because we don't have one yet
- **The lower teeth of the first file must be rescanned** (not all dots visible) — a data-quality issue, not a software issue
- The new dome reference markers **must be printed and tested for real** before confirming they work (regarding attachment, and separable sizes)

---

## 7. What we'd like from the clinic/professor (closing)

- Input on the **3D-printed reference markers** (size, attachment, intraoral-safe material)
- The opportunity to **collect one full round of real data** (rescan + video + bite pose) per the prepared list

---

## (Bonus) Suggested slide outline

1. Cover + goal sentence (item 1)
2. Why we're doing this / comparison to Modjaw–MetiSmile
3. Overview of the 3 approaches (table in item 2)
4. Completed work — approach 1 (with a motion/scan image if available)
5. Completed work — approaches 2 and 3
6. Work in progress — 3D-printed markers (with a dome sketch)
7. Real data-collection plan + accuracy testing
8. Limitations + requests for collaboration
