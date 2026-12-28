import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  Box,
  Building2,
  Download,
  FileCode2,
  FileJson,
  FileText,
  Upload,
} from 'lucide-react';
import { useActiveRoom, useSurveyStore } from '../../store/useSurveyStore';
import {
  computeRoomNetAreaM2,
  getProjectForDisplayMode,
  getRoomForDisplayMode,
  getWallLengthMm,
} from '../../core/geometry';
import { collectProjectUnmeasuredItems } from '../../core/measurement';
import { exportRoomsToDxf } from '../../exporters/dxfExporter';
import { exportRoomsToDae } from '../../exporters/daeExporter';
import { exportProjectToPdf } from '../../exporters/pdfExporter';
import {
  exportProjectToZip,
  importProjectFromZip,
  shareOrDownloadFile,
} from '../../exporters/zipBackup';
import { loadBlobFromDb, saveBlobToDb } from '../../core/storage';
import { compressImageToWebP } from '../../core/media';

export const ReportPreview: React.FC = () => {
  const project = useSurveyStore((s) => s.project);
  const rawActiveRoom = useActiveRoom();
  const geometryMode = useSurveyStore((s) => s.geometryMode);
  const setGeometryMode = useSurveyStore((s) => s.setGeometryMode);
  const exportProject = getProjectForDisplayMode(project, geometryMode);
  const activeRoom = rawActiveRoom ? getRoomForDisplayMode(rawActiveRoom, geometryMode) : undefined;
  const companyProfile = useSurveyStore((s) => s.companyProfile);
  const updateProjectMeta = useSurveyStore((s) => s.updateProjectMeta);
  const updateCompanyProfile = useSurveyStore((s) => s.updateCompanyProfile);
  const setProject = useSurveyStore((s) => s.setProject);
  const setActiveTab = useSurveyStore((s) => s.setActiveTab);

  const [scope, setScope] = useState<'room' | 'project'>('room');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [logoUrl, setLogoUrl] = useState<string | null>(null);
  const [pendingExport, setPendingExport] = useState<null | { label: string; run: () => Promise<void> }>(null);

  const unmeasuredItems = useMemo(
    () => (activeRoom ? collectProjectUnmeasuredItems(project, scope, activeRoom.roomId) : []),
    [project, scope, activeRoom]
  );

  useEffect(() => {
    let active = true;
    let url: string | null = null;
    if (companyProfile.logoBlobKey) {
      loadBlobFromDb(companyProfile.logoBlobKey).then((blob) => {
        if (blob && active) {
          url = URL.createObjectURL(blob);
          setLogoUrl(url);
        }
      });
    } else {
      setLogoUrl(null);
    }
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [companyProfile.logoBlobKey]);

  if (!activeRoom) return null;

  const safeSlug = (project.meta.name || 'site-survey')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-zA-Z0-9_-]+/g, '_')
    .slice(0, 40);

  const guardExport = (label: string, run: () => Promise<void>) => {
    if (unmeasuredItems.length > 0) {
      setPendingExport({ label, run });
      return;
    }
    void run();
  };

  const handleExportPdf = async () => {
    setBusy(true);
    setStatusMsg('Đang tạo Phiếu khảo sát PDF A4...');
    try {
      const blob = await exportProjectToPdf(exportProject, companyProfile, scope, activeRoom.roomId);
      const res = await shareOrDownloadFile(blob, `${safeSlug}.pdf`, 'application/pdf');
      setStatusMsg(res === 'shared' ? 'Đã chia sẻ file PDF A4.' : 'Đã tải xuống file PDF A4.');
    } catch (err) {
      setStatusMsg(`Lỗi xuất PDF A4: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleExportDxf = async () => {
    setBusy(true);
    try {
      const dxfStr = exportRoomsToDxf(exportProject, scope, activeRoom.roomId);
      const blob = new Blob([dxfStr], { type: 'application/dxf' });
      const res = await shareOrDownloadFile(blob, `${safeSlug}.dxf`, 'application/dxf');
      setStatusMsg(res === 'shared' ? 'Đã chia sẻ file AutoCAD .dxf (1:1 mm).' : 'Đã tải xuống AutoCAD .dxf (1:1 mm).');
    } catch (err) {
      setStatusMsg(`Lỗi xuất AutoCAD .dxf: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleExportJson = async () => {
    try {
      const payload =
        scope === 'project'
          ? exportProject
          : { ...exportProject, rooms: [activeRoom] };
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      await shareOrDownloadFile(blob, `${safeSlug}.survey.json`, 'application/json');
      setStatusMsg('Đã xuất dữ liệu SketchUp Plugin (.survey.json).');
    } catch (err) {
      setStatusMsg(`Lỗi xuất .survey.json: ${(err as Error).message}`);
    }
  };

  const handleExportDae = async () => {
    try {
      const daeStr = exportRoomsToDae(exportProject, scope, activeRoom.roomId);
      const blob = new Blob([daeStr], { type: 'model/vnd.collada+xml' });
      await shareOrDownloadFile(blob, `${safeSlug}.dae`, 'model/vnd.collada+xml');
      setStatusMsg('Đã xuất mô hình 3D trực tiếp (.dae — millimeter).');
    } catch (err) {
      setStatusMsg(`Lỗi xuất .dae: ${(err as Error).message}`);
    }
  };

  const handleExportZip = async () => {
    setBusy(true);
    setStatusMsg('Đang đóng gói dự án kèm ảnh & ghi âm...');
    try {
      const blob = await exportProjectToZip(project);
      await shareOrDownloadFile(blob, `${safeSlug}.survey.zip`, 'application/zip');
      setStatusMsg('Đã đóng gói .survey.zip thành công (gửi Zalo / Quick Share / AirDrop).');
    } catch (err) {
      setStatusMsg(`Lỗi đóng gói .survey.zip: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleImportZip = async (file: File | null) => {
    if (!file) return;
    setBusy(true);
    try {
      const imported = await importProjectFromZip(file);
      setProject(imported);
      setStatusMsg(`Đã nhập thành công dự án "${imported.meta.name}" (${imported.rooms.length} phòng).`);
    } catch (err) {
      setStatusMsg(`Lỗi nhập .survey.zip: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleLogoUpload = async (file: File | null) => {
    if (!file) return;
    const compressed = await compressImageToWebP(file, 400, 0.9);
    await saveBlobToDb('company_logo', compressed, compressed.type);
    updateCompanyProfile({ logoBlobKey: 'company_logo' });
    setStatusMsg('Đã cập nhật Logo công ty (lưu offline).');
  };

  const area = computeRoomNetAreaM2(activeRoom);

  return (
    <div className="h-full overflow-auto p-3 sm:p-4">
      <div className="mx-auto grid max-w-6xl gap-4 lg:grid-cols-12">
        {/* Left Column: Export Hub + Metadata + Company Profile */}
        <div className="space-y-4 lg:col-span-5">
          {/* Scope & 1-Tap Export Buttons */}
          <section
            className="space-y-3 rounded-2xl border p-4"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-bold">Xuất bản vẽ 100% Offline</h2>
              <div className="flex items-center gap-1.5">
                <div
                  className="flex rounded-lg border p-0.5 text-xs"
                  style={{ borderColor: 'var(--border-color)', backgroundColor: 'var(--bg-app)' }}
                >
                  <button
                    type="button"
                    onClick={() => setGeometryMode('ortho')}
                    className={`rounded-md px-2 py-1 font-semibold ${
                      geometryMode === 'ortho' ? 'bg-sky-600 text-white' : 'opacity-70'
                    }`}
                  >
                    Vuông 90°
                  </button>
                  <button
                    type="button"
                    onClick={() => setGeometryMode('skew')}
                    className={`rounded-md px-2 py-1 font-semibold ${
                      geometryMode === 'skew' ? 'bg-amber-600 text-white' : 'opacity-70'
                    }`}
                  >
                    Xéo thực tế
                  </button>
                </div>
                <div
                  className="flex rounded-lg border p-0.5 text-xs"
                  style={{ borderColor: 'var(--border-color)', backgroundColor: 'var(--bg-app)' }}
                >
                  <button
                    type="button"
                    onClick={() => setScope('room')}
                    className={`rounded-md px-2 py-1 font-semibold ${
                      scope === 'room' ? 'bg-sky-600 text-white' : 'opacity-70'
                    }`}
                  >
                    Phòng này
                  </button>
                  <button
                    type="button"
                    onClick={() => setScope('project')}
                    className={`rounded-md px-2 py-1 font-semibold ${
                      scope === 'project' ? 'bg-sky-600 text-white' : 'opacity-70'
                    }`}
                  >
                    Cả dự án ({project.rooms.length})
                  </button>
                </div>
              </div>
            </div>

            {unmeasuredItems.length > 0 && (
              <div
                data-testid="export-unmeasured-warning"
                className="rounded-xl border border-amber-500/50 bg-amber-500/10 px-3 py-2 text-xs text-amber-300"
              >
                <div className="flex items-center gap-1.5 font-bold">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  <span>Còn {unmeasuredItems.length} số đo chưa bắn thước (~ mờ)</span>
                </div>
                <p className="mt-1 opacity-85">
                  File PDF sẽ giữ dấu <span className="font-mono italic">~</span> màu nhạt cho các số chưa đo; AutoCAD (.dxf) xuất số sạch.
                </p>
              </div>
            )}

            {pendingExport && (
              <div
                data-testid="export-confirm-banner"
                className="space-y-2 rounded-xl border border-amber-400 bg-amber-500/15 p-3 text-xs"
              >
                <div className="font-bold text-amber-300">
                  Xác nhận xuất {pendingExport.label} khi còn {unmeasuredItems.length} số chưa đo?
                </div>
                <ul className="max-h-24 list-disc space-y-0.5 overflow-y-auto pl-4 opacity-90">
                  {unmeasuredItems.slice(0, 5).map((it) => (
                    <li key={it.id}>{it.label}</li>
                  ))}
                  {unmeasuredItems.length > 5 && (
                    <li>... và {unmeasuredItems.length - 5} mục khác</li>
                  )}
                </ul>
                <div className="flex gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => {
                      const action = pendingExport.run;
                      setPendingExport(null);
                      void action();
                    }}
                    data-testid="confirm-export-anyway"
                    className="rounded-lg bg-amber-500 px-3 py-1.5 font-bold text-slate-950"
                  >
                    Xuất luôn
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setPendingExport(null);
                      setActiveTab('plan');
                    }}
                    className="rounded-lg border px-3 py-1.5 font-semibold"
                    style={{ borderColor: 'var(--border-color)' }}
                  >
                    Quay lại đo bổ sung
                  </button>
                </div>
              </div>
            )}

            {statusMsg && (
              <div className="rounded-xl border border-emerald-500/50 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-400">
                {statusMsg}
              </div>
            )}

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => guardExport('PDF A4', handleExportPdf)}
                data-testid="export-pdf-btn"
                className="touch-btn flex items-center justify-center gap-2 rounded-xl bg-red-600 px-3 py-2.5 text-xs font-bold text-white shadow active:scale-95 disabled:opacity-50"
              >
                <FileText className="h-4 w-4" /> Xuất PDF (A4 Vector)
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => guardExport('AutoCAD (.dxf)', handleExportDxf)}
                data-testid="export-dxf-btn"
                className="touch-btn flex items-center justify-center gap-2 rounded-xl bg-sky-600 px-3 py-2.5 text-xs font-bold text-white shadow active:scale-95 disabled:opacity-50"
              >
                <FileCode2 className="h-4 w-4" /> Xuất AutoCAD (.dxf)
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => guardExport('SketchUp (.survey.json)', handleExportJson)}
                data-testid="export-json-btn"
                className="touch-btn flex items-center justify-center gap-2 rounded-xl bg-emerald-600 px-3 py-2.5 text-xs font-bold text-white shadow active:scale-95 disabled:opacity-50"
              >
                <FileJson className="h-4 w-4" /> SketchUp (.survey.json)
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => guardExport('SketchUp 3D (.dae)', handleExportDae)}
                data-testid="export-dae-btn"
                className="touch-btn flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-3 py-2.5 text-xs font-bold text-white shadow active:scale-95 disabled:opacity-50"
              >
                <Box className="h-4 w-4" /> SketchUp 3D (.dae)
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={handleExportZip}
                data-testid="export-zip-btn"
                className="touch-btn flex items-center justify-center gap-2 rounded-xl border px-3 py-2.5 text-xs font-bold active:scale-95"
                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
              >
                <Archive className="h-4 w-4 text-amber-400" /> Xuất Gói (.survey.zip)
              </button>
              <label
                className="touch-btn flex cursor-pointer items-center justify-center gap-2 rounded-xl border px-3 py-2.5 text-xs font-bold"
                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
              >
                <Upload className="h-4 w-4 text-sky-400" /> Nhập (.survey.zip)
                <input
                  type="file"
                  accept=".zip"
                  className="hidden"
                  onChange={(e) => {
                    handleImportZip(e.target.files?.[0] ?? null);
                    e.target.value = '';
                  }}
                />
              </label>
            </div>

            <a
              href="/plugins/SiteSurveyImporter.rbz"
              download="SiteSurveyImporter.rbz"
              className="touch-btn flex w-full items-center justify-center gap-2 rounded-xl border border-emerald-500/50 bg-emerald-500/10 px-3 py-2 text-xs font-bold text-emerald-400"
            >
              <Download className="h-4 w-4" /> Tải Plugin SketchUp Pro (SiteSurveyImporter.rbz)
            </a>
          </section>

          {/* Project Metadata */}
          <section
            className="space-y-2.5 rounded-2xl border p-4 text-xs"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
          >
            <h3 className="text-sm font-bold">Thông tin công trình</h3>
            <div className="grid grid-cols-2 gap-2">
              <label className="col-span-2">
                <span className="opacity-70">Tên công trình</span>
                <input
                  type="text"
                  value={project.meta.name}
                  onChange={(e) => updateProjectMeta({ name: e.target.value })}
                  className="mt-1 w-full rounded-lg border px-2.5 py-2"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                />
              </label>
              <label>
                <span className="opacity-70">Khách hàng</span>
                <input
                  type="text"
                  value={project.meta.client}
                  onChange={(e) => updateProjectMeta({ client: e.target.value })}
                  className="mt-1 w-full rounded-lg border px-2.5 py-2"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                />
              </label>
              <label>
                <span className="opacity-70">Kỹ thuật viên</span>
                <input
                  type="text"
                  value={project.meta.surveyor}
                  onChange={(e) => updateProjectMeta({ surveyor: e.target.value })}
                  className="mt-1 w-full rounded-lg border px-2.5 py-2"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                />
              </label>
              <label className="col-span-2">
                <span className="opacity-70">Địa chỉ</span>
                <input
                  type="text"
                  value={project.meta.address}
                  onChange={(e) => updateProjectMeta({ address: e.target.value })}
                  className="mt-1 w-full rounded-lg border px-2.5 py-2"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                />
              </label>
            </div>
          </section>

          {/* Company Profile (PDF A4 Title Block) */}
          <section
            className="space-y-2.5 rounded-2xl border p-4 text-xs"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
          >
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-1.5 text-sm font-bold">
                <Building2 className="h-4 w-4 text-sky-400" /> Hồ sơ công ty (Khung tên PDF)
              </h3>
              <label className="cursor-pointer rounded-lg border border-sky-500/50 px-2.5 py-1 text-[11px] font-semibold text-sky-400">
                + Logo
                <input
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => {
                    handleLogoUpload(e.target.files?.[0] ?? null);
                    e.target.value = '';
                  }}
                />
              </label>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <label className="col-span-2">
                <span className="opacity-70">Tên công ty</span>
                <input
                  type="text"
                  value={companyProfile.companyName}
                  onChange={(e) => updateCompanyProfile({ companyName: e.target.value })}
                  className="mt-1 w-full rounded-lg border px-2.5 py-2"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                />
              </label>
              <label>
                <span className="opacity-70">Số điện thoại</span>
                <input
                  type="text"
                  value={companyProfile.phone}
                  onChange={(e) => updateCompanyProfile({ phone: e.target.value })}
                  className="mt-1 w-full rounded-lg border px-2.5 py-2"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                />
              </label>
              <label>
                <span className="opacity-70">Website</span>
                <input
                  type="text"
                  value={companyProfile.website}
                  onChange={(e) => updateCompanyProfile({ website: e.target.value })}
                  className="mt-1 w-full rounded-lg border px-2.5 py-2"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                />
              </label>
            </div>
          </section>
        </div>

        {/* Right Column: Live A4 Survey Sheet Preview */}
        <div className="lg:col-span-7">
          <div className="force-light-surface mx-auto max-w-[680px] rounded-xl bg-white p-5 text-slate-900 shadow-2xl">
            <div className="flex items-center gap-3 rounded-lg bg-slate-900 p-3 text-white">
              {logoUrl && (
                <img src={logoUrl} alt="Logo" className="h-12 w-12 rounded bg-white object-contain p-1" />
              )}
              <div className="flex-1">
                <div className="text-sm font-bold">{companyProfile.companyName}</div>
                <div className="text-[11px] text-slate-300">
                  PHIẾU KHẢO SÁT HIỆN TRẠNG NỘI THẤT (Đơn vị: mm)
                </div>
                <div className="text-[10px] text-slate-400">
                  {companyProfile.phone} {companyProfile.website ? `• ${companyProfile.website}` : ''}
                </div>
              </div>
              <div className="text-right text-[10px] text-slate-300">
                <div>Ngày: {project.meta.date}</div>
                <div>KTV: {project.meta.surveyor}</div>
              </div>
            </div>

            <div className="mt-3 grid grid-cols-2 gap-1 rounded-lg border border-slate-300 p-2.5 text-xs">
              <div>
                <strong>Công trình:</strong> {project.meta.name}
              </div>
              <div>
                <strong>Khách hàng:</strong> {project.meta.client || '—'}
              </div>
              <div className="col-span-2">
                <strong>Phòng:</strong> {activeRoom.name} • <strong>Diện tích lọt lòng:</strong>{' '}
                {area.toFixed(2)} m² • <strong>Trần:</strong> {activeRoom.ceilingHeight} mm
                {activeRoom.mepPoints && activeRoom.mepPoints.length > 0 && (
                  <span> • <strong>MEP giữa phòng:</strong> {activeRoom.mepPoints.length}</span>
                )}
              </div>
            </div>

            <div className="mt-3 overflow-x-auto">
              <table className="w-full border-collapse text-left text-[11px]">
                <thead>
                  <tr className="bg-slate-100">
                    <th className="border border-slate-300 px-2 py-1">Tường</th>
                    <th className="border border-slate-300 px-2 py-1">Dài (mm)</th>
                    <th className="border border-slate-300 px-2 py-1">Dày</th>
                    <th className="border border-slate-300 px-2 py-1">Cửa đi / Cửa sổ</th>
                    <th className="border border-slate-300 px-2 py-1">MEP / Dầm / Rèm</th>
                  </tr>
                </thead>
                <tbody>
                  {activeRoom.walls.map((w) => (
                    <tr key={w.id}>
                      <td className="border border-slate-300 px-2 py-1 font-bold">{w.label}</td>
                      <td className="border border-slate-300 px-2 py-1 font-mono">
                        {getWallLengthMm(activeRoom, w)}
                      </td>
                      <td className="border border-slate-300 px-2 py-1 font-mono">{w.thickness}</td>
                      <td className="border border-slate-300 px-2 py-1">
                        {w.openings.length > 0
                          ? w.openings
                              .map((o) =>
                                o.type === 'door'
                                  ? `CĐ ${o.width}×${o.height}`
                                  : `CS ${o.width} (C1:${o.sillHeight}/C2:${o.height})`
                              )
                              .join(', ')
                          : '—'}
                      </td>
                      <td className="border border-slate-300 px-2 py-1">
                        MEP:{w.mepPoints.length} • Dầm:{w.beams.length} • Rèm:{w.curtainBoxes.length}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
