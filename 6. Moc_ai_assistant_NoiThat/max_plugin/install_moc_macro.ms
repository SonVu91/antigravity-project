-- Drag and drop this file into 3ds Max 2023 viewport to install:
-- macroScript MOC_Builder_Panel | category:"MOC Builder"
(
    local scriptDir = getFilenamePath (getSourceFileName())
    local launcherPath = scriptDir + "launcher.py"

    if not (doesFileExist launcherPath) then
    (
        messageBox ("ERROR: Could not find launcher.py at:\n" + launcherPath + "\n\nPlease run install_moc_macro.ms from inside the max_plugin folder.") title:"MOC Builder Installer"
    )
    else
    (
        local userMacrosDir = getDir #userMacros
        if not (doesDirectoryExist userMacrosDir) do makeDir userMacrosDir

        local mcrPath = userMacrosDir + "\\MOC_Builder-MOC_Builder_Panel.mcr"
        local mcrFile = createFile mcrPath

        if mcrFile == undefined then
        (
            messageBox ("ERROR: Could not write MacroScript file at:\n" + mcrPath) title:"MOC Builder Installer"
        )
        else
        (
            format "macroScript MOC_Builder_Panel\n" to:mcrFile
            format "category:\"MOC Builder\"\n" to:mcrFile
            format "buttonText:\"MOC Builder\"\n" to:mcrFile
            format "toolTip:\"Mo giao dien MOC 3ds Max 2023 & Corona 9 Builder\"\n" to:mcrFile
            format "(\n" to:mcrFile
            format "    on execute do\n" to:mcrFile
            format "    (\n" to:mcrFile
            format "        python.ExecuteFile @\"%\"\n" launcherPath to:mcrFile
            format "    )\n" to:mcrFile
            format ")\n" to:mcrFile
            close mcrFile

            fileIn mcrPath

            messageBox ("MOC Builder MacroScript installed successfully!\n\nNext step: Customize -> Customize User Interface -> Category: MOC Builder") title:"MOC Builder Installer"
        )
    )
)
