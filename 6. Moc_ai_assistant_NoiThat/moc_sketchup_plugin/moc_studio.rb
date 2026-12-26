# MỘC Studio v6 — SketchUp 2023+ Extension Entry Point
# Liên kết trực tiếp vào repo Git qua `install_moc_sketchup.bat` (moc_studio_loader.rb).

require "sketchup.rb"
require "extensions.rb"

module MocStudioV6
  PLUGIN_DIR = File.dirname(__FILE__)
  MAIN_RB = File.join(PLUGIN_DIR, "moc_studio", "main")

  unless file_loaded?(__FILE__)
    ext = SketchupExtension.new("MOC Studio v6", MAIN_RB)
    ext.version     = "6.5.0-alpha"
    ext.description = "MOC Studio v6.5 — SketchUp Builder chuan ABF, BOM/MEP, AI Render va Hybrid Agentic Live Bridge."
    ext.copyright   = "2026 MOC Studio"
    ext.creator     = "MOC AI Assistant"
    Sketchup.register_extension(ext, true)
    file_loaded(__FILE__)
  end
end
