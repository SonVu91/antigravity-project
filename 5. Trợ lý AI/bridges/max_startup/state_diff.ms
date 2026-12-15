-- Antigravity State Diff Extractor for 3ds Max 2023 (MAXScript)
-- Exports object bounding boxes (mm) and material names to JSON for before/after RLHF comparison.

fn escapeJsonStr s = (
    local out = substituteString (s as string) "\\" "\\\\"
    out = substituteString out "\"" "\\\""
    out
)

fn exportAntigravitySceneState outPath = (
    local scaleToMM = case units.SystemType of (
        #millimeters: 1.0
        #centimeters: 10.0
        #meters: 1000.0
        #inches: 25.4
        #feet: 304.8
        default: 1.0
    )
    local f = createFile outPath
    if f == undefined do return false
    format "{\n  \"scene\": \"%\",\n  \"nodes\": [\n" (escapeJsonStr maxFileName) to:f
    local total = objects.count
    for i = 1 to total do (
        local o = objects[i]
        local bmin = o.min * scaleToMM
        local bmax = o.max * scaleToMM
        local mname = if o.material != undefined then (escapeJsonStr o.material.name) else ""
        local comma = if i < total then "," else ""
        format "    {\"name\":\"%\",\"material\":\"%\",\"min\":[%,%,%],\"max\":[%,%,%]}%\n" \
            (escapeJsonStr o.name) mname bmin.x bmin.y bmin.z bmax.x bmax.y bmax.z comma to:f
    )
    format "  ]\n}\n" to:f
    close f
    true
)
