# frozen_string_literal: true
# Batch metadata extractor for past SketchUp (.skp) project files.
# Reads Tags, Materials, and Group/Component dimensions (mm) for Portfolio Learning.

require 'json'
require 'fileutils'

module Antigravity3D
  module SketchUpBatchExtractor
    def self.extract_active_model(output_json_path)
      model = Sketchup.active_model
      tags = model.layers.map(&:name)
      materials = model.materials.map do |m|
        {
          name: m.name,
          display_name: m.display_name,
          texture: m.texture ? m.texture.filename : nil
        }
      end

      components = []
      model.active_entities.each do |ent|
        next unless ent.is_a?(Sketchup::Group) || ent.is_a?(Sketchup::ComponentInstance)
        bb = ent.bounds
        components << {
          name: ent.name.empty? ? ent.definition.name : ent.name,
          tag: ent.layer ? ent.layer.name : 'Untagged',
          width_mm: (bb.max.x - bb.min.x).to_mm.round(1),
          depth_mm: (bb.max.y - bb.min.y).to_mm.round(1),
          height_mm: (bb.max.z - bb.min.z).to_mm.round(1)
        }
      end

      report = {
        file_path: model.path,
        tags: tags,
        materials: materials,
        component_count: components.length,
        components: components.first(200)
      }
      FileUtils.mkdir_p(File.dirname(output_json_path))
      File.write(output_json_path, JSON.pretty_generate(report))
      report
    end
  end
end
