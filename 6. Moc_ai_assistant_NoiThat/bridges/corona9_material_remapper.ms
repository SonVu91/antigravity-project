/*
  MỘC v6 — Corona 9 Material Remapper (Cầu nối 1-click 3ds Max 2023 + Corona 9 VIP)
  Dùng sau khi Import trực tiếp file .skp (v2020) từ MỘC Studio vào 3ds Max 2023.
  Ánh xạ tự động các tên vật liệu chuẩn ABF trong config/catalogs/workshop_materials.json
  sang CoronaPhysicalMtl mà vẫn bảo toàn màu BaseColor gốc từ SketchUp.
*/

fn mocExtractBaseColor srcMtl fallbackCol = (
    local col = fallbackCol
    try (
        if isProperty srcMtl #diffuse then col = srcMtl.diffuse
        else if isProperty srcMtl #baseColor then col = srcMtl.baseColor
    ) catch ()
    col
)

fn mocBuildCoronaMtlByName matName srcMtl = (
    local lname = toLower (trimLeft (trimRight matName))
    local cMtl = undefined

    if (findString lname "mdf thung 17mm" != undefined) or (findString lname "mdf hau 6mm" != undefined) then (
        cMtl = CoronaPhysicalMtl name:(matName + "_Corona")
        cMtl.baseColor = mocExtractBaseColor srcMtl (color 242 240 235)
        cMtl.baseRoughness = 0.38
        cMtl.baseIor = 1.52
    ) else if (findString lname "mdf canh 17mm" != undefined) then (
        cMtl = CoronaPhysicalMtl name:(matName + "_Corona")
        cMtl.baseColor = mocExtractBaseColor srcMtl (color 248 248 246)
        cMtl.baseRoughness = 0.12
        cMtl.baseIor = 1.52
    ) else if (findString lname "nhua wpb 17mm" != undefined) then (
        cMtl = CoronaPhysicalMtl name:(matName + "_Corona")
        cMtl.baseColor = color 235 240 245
        cMtl.baseRoughness = 0.28
        cMtl.baseIor = 1.50
    ) else if (findString lname "da mat bep" != undefined) then (
        cMtl = CoronaPhysicalMtl name:(matName + "_Corona")
        cMtl.baseColor = mocExtractBaseColor srcMtl (color 244 243 240)
        cMtl.baseRoughness = 0.08
        cMtl.baseIor = 1.56
        try (cMtl.clearcoatAmount = 0.35; cMtl.clearcoatRoughness = 0.05) catch ()
    ) else if (findString lname "kinh op bep" != undefined) then (
        cMtl = CoronaPhysicalMtl name:(matName + "_Corona")
        cMtl.baseColor = mocExtractBaseColor srcMtl (color 232 240 238)
        cMtl.baseRoughness = 0.04
        cMtl.baseIor = 1.52
    ) else if (findString lname "canh kinh" != undefined) then (
        cMtl = CoronaPhysicalMtl name:(matName + "_Corona")
        cMtl.baseColor = mocExtractBaseColor srcMtl (color 210 200 190)
        cMtl.baseRoughness = 0.02
        cMtl.refractionAmount = 0.85
        try (cMtl.thinShell = true) catch ()
    ) else if (findString lname "nhom khung" != undefined) or (findString lname "inox phu kien" != undefined) then (
        cMtl = CoronaPhysicalMtl name:(matName + "_Corona")
        cMtl.baseColor = mocExtractBaseColor srcMtl (color 185 190 195)
        try (cMtl.metalnessMode = 1) catch ()
        cMtl.baseRoughness = 0.24
    )

    cMtl
)

fn mocRemapToCorona9 = (
    if (CoronaPhysicalMtl == undefined) then (
        messageBox "Khong tim thay CoronaPhysicalMtl! Vui long cai dat & kich hoat Corona 9 truoc khi chay." title:"MOC v6 Corona Bridge"
        return 0
    )

    local convertedCount = 0
    local cacheNames = #()
    local cacheMtls = #()

    fn getOrConvert mtl &cNames &cMtls &cnt = (
        if mtl == undefined then return mtl
        if classOf mtl == CoronaPhysicalMtl then return mtl
        local idx = findItem cNames mtl.name
        if idx > 0 then return cMtls[idx]
        local newMtl = mocBuildCoronaMtlByName mtl.name mtl
        if newMtl != undefined then (
            append cNames mtl.name
            append cMtls newMtl
            cnt += 1
            return newMtl
        )
        mtl
    )

    try (
        for obj in objects where obj.material != undefined do (
            if classOf obj.material == Multimaterial then (
                local mm = obj.material
                for i = 1 to mm.materialList.count do (
                    if mm.materialList[i] != undefined then (
                        mm.materialList[i] = getOrConvert mm.materialList[i] &cacheNames &cacheMtls &convertedCount
                    )
                )
            ) else (
                obj.material = getOrConvert obj.material &cacheNames &cacheMtls &convertedCount
            )
        )
        format "[MOC v6] Da doi thanh cong % vat lieu sang CoronaPhysicalMtl.\n" convertedCount
        messageBox ("Da chuyen doi thanh cong " + (convertedCount as string) + " vat lieu chuan ABF sang Corona 9!") title:"MOC v6 — Corona 9 Remapper"
    ) catch (
        local errMsg = getCurrentException()
        format "[MOC v6] Loi chuyen doi vat lieu Corona 9: %\n" errMsg
        messageBox ("Loi khi chuyen doi vat lieu Corona 9:\n" + errMsg) title:"MOC v6 — Corona 9 Remapper"
    )
    convertedCount
)

try (destroyDialog mocCorona9RemapperRollout) catch ()
rollout mocCorona9RemapperRollout "MOC v6 — Corona 9 Material Remapper" width:320 height:96 (
    label lblInfo "Chuyen doi 1-click vat lieu SKP (chuan ABF) -> Corona 9" pos:[16,14] width:288
    button btnRemap "Doi Vat Lieu Corona 9 (1-Click)" pos:[16,42] width:288 height:36
    on btnRemap pressed do (
        mocRemapToCorona9()
    )
)
createDialog mocCorona9RemapperRollout
