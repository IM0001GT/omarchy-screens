// Runs the panel's own selection and Apply code (Model.js) on a display-ctl
// `state` snapshot, the way Screens.qml does: pick a display, a resolution,
// then a refresh rate by its label, and print the Apply payload.
//
//   node ui_flow.js <name> <resolution label> <refresh label> < state.json
const Model = require("../Model.js")

const [name, resLabel, hzLabel] = process.argv.slice(2)
const data = JSON.parse(require("fs").readFileSync(0, "utf8"))
const monitors = Model.clone(data.monitors)
const idx = monitors.findIndex((m) => m.name === name)
if (idx < 0) throw new Error("no display " + name)

// Screens.qml mutateSelected + resizeSelected, as setResolution / setMode do.
function resize(mutator) {
  const m = monitors[idx]
  const oldW = Model.logicalW(m)
  const oldH = Model.logicalH(m)
  mutator(m)
  const dim = Model.sizeFromMode(m.mode)
  if (dim.width) m.width = dim.width
  if (dim.height) m.height = dim.height
  Model.applyLogicalSize(m)
  Model.reflowAfterResize(monitors, idx, oldW, oldH)
}

const res = Model.resolutionOptions(monitors[idx]).find((o) => o.label === resLabel)
if (!res) throw new Error("no resolution option " + resLabel)
resize((m) => {
  const hz = parseFloat(String(m.mode || "").split("@")[1])
  m.mode = Model.pickMode(m, res.value, hz)
})
const hz = Model.refreshOptions(monitors[idx]).find((o) => o.label === hzLabel)
if (!hz) throw new Error("no refresh option " + hzLabel + " in " +
  JSON.stringify(Model.refreshOptions(monitors[idx]).map((o) => o.label)))
resize((m) => { m.mode = hz.value })

const body = Model.applyPayload(Model.normalizeOrigin(Model.clone(monitors)))
if (data.safety && data.safety.configHash) body.configHash = String(data.safety.configHash)
process.stdout.write(JSON.stringify(body))
