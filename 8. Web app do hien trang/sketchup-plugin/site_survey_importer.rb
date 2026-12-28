require 'sketchup.rb'
require 'extensions.rb'

module SiteSurveyPro
  unless file_loaded?(__FILE__)
    ext = SketchupExtension.new('Site-Survey Pro Importer', 'site_survey_importer/main')
    ext.description = 'Nhập dữ liệu khảo sát hiện trạng (.survey.json v1.4) dựng Native Solid Groups chính xác 0mm (Sàn, Tường đục cửa C1/C2, Cột, Dầm, Hộp rèm, MEP) kèm Tags & Scenes.'
    ext.version     = '1.4.0'
    ext.copyright   = 'Site-Survey Pro © 2026'
    ext.creator     = 'Site-Survey Pro'
    Sketchup.register_extension(ext, true)
    file_loaded(__FILE__)
  end
end
