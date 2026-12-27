## How to get a custom 3D model

The model of a turntable, tonearm, headshell or cartridge is made by your LLM (Claude, ChatGPT, Gemini …). It gets from you the **format description** and the **materials about the device** and returns a `.json` file that you upload here. The better the materials you give, the more faithful the model you get - and above all the more accurate the **numbers** (the arm length, the overhang, the weights, the stylus radii) from which the simulation computes.

### The procedure in five steps

1. Open a new conversation in your LLM. Choose a model with good reasoning and the **ability to run code** (data analysis / a code interpreter) - the JSON then comes out without syntax errors.
2. In the **LLM specification** tab click **Copy the whole specification** and paste it as the first message (or attach it as an `.md` file).
3. Attach the materials (below) and say what you want: for example copy the “starting prompt” from the end of this guide.
4. Paste the LLM's answer (or the files from it) into the **Upload** tab. The app checks the model and shows the errors and the warnings.
5. If there are errors, click **Copy errors for the LLM**, paste them into the conversation and ask for a fix. After adding the model, inspect it in 3D and compare it with the photographs; describe the differences in words (“the front face is 2 mm higher”) and the LLM returns a corrected file.

### What to give the LLM - by importance

**The most important (without these data the model will not be even approximately right):**

- **The manufacturer's PDF manual / data sheet** - upload it directly into the conversation. It holds the values the simulation needs.
- **A dimensioned drawing** (“technical drawing”, “dimensions”) - it is usually in the manual, in the catalog or on the manufacturer's page. The best are the views from above and from the side, and for a cartridge also from below and from the front.
- **At least 4 photographs**: from the front, the side, above and the back (for a cartridge from below, focused on the front face and the stylus). Take the photographs from a larger distance and zoom in (not with a wide-angle lens up close, which distorts), and on every photograph a ruler or another known dimension should be laid.
- **The exact name and the production year/revision** of the device. The same names sometimes have several versions.

**The numbers the LLM should find or that you should have told it:**

| Component | Data |
|---|---|
| **Tonearm** | the effective length, the pivot-platter axis distance (mounting distance), the overhang, the offset angle (or the null points r1 and r2), the effective mass, the pivot height above the record, the bearing (unipivot / gimbal), the counterweight mass range, the anti-skate type, the VTA adjustability |
| **Headshell** | the mounting hole spacing (the standard 12.7 mm), the distance of the holes from the collar, the weight, the slot length |
| **Cartridge** | the weight, the compliance (and at what frequency), the recommended tracking force, the stylus type and radii (r_scan × r_side), how the diamond is mounted (nude/bonded), the cantilever length, the body dimensions (w × l × h), the stylus position relative to the holes |
| **Turntable** | the platter diameter and weight, the height and construction of the sub-platter, the drive type (belt / direct), the chassis dimensions, the size and position of the motor, the arm position (the azimuth and the distance of the pivot from the spindle), the foot height |

**Useful in addition:** photographs of details (the feet, the controls, the counterweight, the lift, the anti-skate selector), a link to a review with measured dimensions, your own measured values (a caliper is better than an estimate from a photograph) and information about which parts matter to you (e.g. “I care most about the exact front face of the cartridge”).

### Tips for a better result

- **Ask for a parameter table first.** A good first step is: “First list me a table of all the values you found (value, unit, source: manual page / drawing / estimate from a photo), and ask about what is missing.” Errors in numbers are fixed more easily than in geometry.
- **One device at a time and in stages.** First `physics` (the numbers), then a rough shape, then the details. Let the LLM say what is an estimate.
- **The setup as a whole.** The turntable, arm, headshell and cartridge must fit together (the details are in the specification, §8). If you make them all in one conversation, the LLM watches this by itself; if you make the models in parts, have it repeat the same `holeX`, `collarToTip`, `deckZ`.
- **A long answer may be cut off.** Ask for a split into several files (the specification describes the files with `"append": true`, which the app joins with the previous part by itself).
- **Compare with a photograph.** Switch the view in the app (Overview / Top view / Arm / Cartridge), take a screenshot and send it to the LLM with a description of what does not fit. The rule is: one change = one request.
- **Invent nothing.** The LLM specification orders the estimates to be marked in the notes. Check them - above all the arm length and the stylus radii, because the analysis results depend on them.
- **Privacy and sharing.** The model is first stored only in this browser. When you are satisfied with it and the server allows it, the **Publish on server** button (the tab *My and shared models*) makes it available to all users; only you can then change or remove it, from this browser. Do you want to move it to another computer? Download it as a `.json` and upload it there.

### The starting prompt (copy and fill in)

```
I attached the manual (PDF), a dimensioned drawing and photographs of the component: <BRAND MODEL>.
According to the attached format specification vsa3d-model/1 create a model of the category <turntable | tonearm | headshell | cartridge | a whole setup>.
Procedure: 1) list a table of parameters (value, unit, source, certainty) and ask about what is missing;
2) after my confirmation create a file with the physics and the basic geometry; 3) then the details according to my comments.
Write the texts (name, notes, sources, specs) in English. Always mark estimates in notes.
Output: every file in a separate ```json block, without comments, units mm and degrees. At the end give the checklist from §10.
```

After uploading you can edit the file at any time: download it in **My models**, paste it into the conversation and write what to change.
