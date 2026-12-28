import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  Download,
  FolderOpen,
  Layers,
  Moon,
  PenTool,
  Plus,
  Redo2,
  Sun,
  Trash2,
  Undo2,
  Zap,
} from 'lucide-react';
import { useActiveRoom, useSurveyStore } from '../../store/useSurveyStore';
import { computeRoomNetAreaM2 } from '../../core/geometry';
import { validateRoom } from '../../core/validator';
import { listProjectsFromDb, type StoredProjectRecord } from '../../core/storage';

export const TopHeader: React.FC = () => {
  const project = useSurveyStore((s) => s.project);
  const activeRoom = useActiveRoom();
  const activeLayer = useSurveyStore((s) => s.activeLayer);
  const palmRejection = useSurveyStore((s) => s.palmRejection);
  const theme = useSurveyStore((s) => s.theme);
  const selectRoom = useSurveyStore((s) => s.selectRoom);
  const addRoom = useSurveyStore((s) => s.addRoom);
  const duplicateActiveRoom = useSurveyStore((s) => s.duplicateActiveRoom);
  const deleteRoom = useSurveyStore((s) => s.deleteRoom);
  const setActiveLayer = useSurveyStore((s) => s.setActiveLayer);
  const togglePalmRejection = useSurveyStore((s) => s.togglePalmRejection);
  const toggleTheme = useSurveyStore((s) => s.toggleTheme);
  const setSelected = useSurveyStore((s) => s.setSelected);
  const setActiveTab = useSurveyStore((s) => s.setActiveTab);
  const setProject = useSurveyStore((s) => s.setProject);
  const createNewProject = useSurveyStore((s) => s.createNewProject);

  const [showIssues, setShowIssues] = useState(false);
  const [showAddRoom, setShowAddRoom] = useState(false);
  const [newRoomName, setNewRoomName] = useState('');
  const [showProjects, setShowProjects] = useState(false);
  const [savedProjects, setSavedProjects] = useState<StoredProjectRecord[]>([]);

  const areaM2 = useMemo(
    () => (activeRoom ? computeRoomNetAreaM2(activeRoom) : 0),
    [activeRoom]
  );
  const issues = useMemo(
    () => (activeRoom ? validateRoom(activeRoom) : []),
    [activeRoom]
  );
  const errorCount = issues.filter((i) => i.severity === 'error').length;

  const handleUndo = () => {
    useSurveyStore.temporal.getState().undo();
  };
  const handleRedo = () => {
    useSurveyStore.temporal.getState().redo();
  };

  const openProjectList = async () => {
    const list = await listProjectsFromDb();
    setSavedProjects(list);
    setShowProjects(true);
  };

  return (
    <header
      className="relative z-30 flex shrink-0 flex-wrap items-center justify-between gap-1.5 border-b px-2 py-1 sm:gap-2 sm:px-3 sm:py-1.5"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-color)',
      }}
    >
      {/* Left: Project + Room Selector */}
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          onClick={openProjectList}
          title="Quản lý dự án offline"
          className="touch-btn flex items-center gap-1.5 rounded-lg border px-2.5 text-xs font-semibold"
          style={{
            borderColor: 'var(--border-color)',
            backgroundColor: 'var(--bg-app)',
          }}
        >
          <FolderOpen className="h-4 w-4 text-sky-400" />
          <span className="hidden max-w-[140px] truncate md:inline">
            {project.meta.name}
          </span>
        </button>

        <select
          aria-label="Chọn phòng"
          value={activeRoom?.roomId || ''}
          onChange={(e) => selectRoom(e.target.value)}
          className="h-[44px] max-w-[155px] rounded-lg border px-2 text-sm font-semibold outline-none sm:max-w-[200px]"
          style={{
            backgroundColor: 'var(--bg-app)',
            borderColor: 'var(--border-color)',
            color: 'var(--text-primary)',
          }}
        >
          {project.rooms.map((r) => (
            <option key={r.roomId} value={r.roomId}>
              {r.name}
            </option>
          ))}
        </select>

        <button
          type="button"
          onClick={() => {
            setNewRoomName(`Phòng ${project.rooms.length + 1}`);
            setShowAddRoom(true);
          }}
          title="Thêm phòng mới"
          className="touch-btn flex items-center justify-center rounded-lg bg-sky-600 px-2.5 text-xs font-semibold text-white active:scale-95"
        >
          <Plus className="h-4 w-4" />
          <span className="ml-1 hidden sm:inline">Phòng</span>
        </button>

        <button
          type="button"
          onClick={duplicateActiveRoom}
          title="Nhân bản phòng hiện tại"
          className="touch-btn flex items-center justify-center rounded-lg border px-2 text-xs"
          style={{
            borderColor: 'var(--border-color)',
            backgroundColor: 'var(--bg-app)',
          }}
        >
          <Copy className="h-4 w-4" />
        </button>
      </div>

      {/* Center: Validator Badge + Architecture/MEP Layer Switch */}
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          onClick={() => setShowIssues((v) => !v)}
          data-testid="validator-badge"
          className={`touch-btn flex items-center gap-1.5 rounded-lg border px-2.5 text-xs font-bold ${
            errorCount > 0
              ? 'border-red-500/70 bg-red-500/15 text-red-400'
              : issues.length > 0
                ? 'border-amber-500/70 bg-amber-500/15 text-amber-400'
                : 'border-emerald-500/60 bg-emerald-500/15 text-emerald-400'
          }`}
        >
          {errorCount > 0 ? (
            <AlertTriangle className="h-4 w-4" />
          ) : (
            <CheckCircle2 className="h-4 w-4" />
          )}
          <span>
            {areaM2.toFixed(2)} m² • {issues.length} lỗi
          </span>
        </button>

        <div
          className="flex h-[44px] items-center rounded-lg border p-0.5"
          style={{
            borderColor: 'var(--border-color)',
            backgroundColor: 'var(--bg-app)',
          }}
        >
          <button
            type="button"
            onClick={() => setActiveLayer('architecture')}
            className={`flex h-full items-center gap-1 rounded-md px-2.5 text-xs font-semibold transition ${
              activeLayer === 'architecture'
                ? 'bg-sky-600 text-white'
                : 'opacity-75'
            }`}
          >
            <Layers className="h-3.5 w-3.5" />
            <span>Hiện trạng</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveLayer('mep')}
            className={`flex h-full items-center gap-1 rounded-md px-2.5 text-xs font-semibold transition ${
              activeLayer === 'mep'
                ? 'bg-amber-600 text-white'
                : 'opacity-75'
            }`}
          >
            <Zap className="h-3.5 w-3.5" />
            <span>Điện nước</span>
          </button>
        </div>
      </div>

      {/* Right: Undo/Redo, Pen Mode, Sunlight Mode, SU .rbz */}
      <div className="flex items-center gap-1">
        <button
          type="button"
          onClick={handleUndo}
          title="Hoàn tác (Ctrl+Z)"
          className="touch-btn flex items-center justify-center rounded-lg border px-2"
          style={{ borderColor: 'var(--border-color)', backgroundColor: 'var(--bg-app)' }}
        >
          <Undo2 className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={handleRedo}
          title="Làm lại (Ctrl+Y)"
          className="touch-btn flex items-center justify-center rounded-lg border px-2"
          style={{ borderColor: 'var(--border-color)', backgroundColor: 'var(--bg-app)' }}
        >
          <Redo2 className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={togglePalmRejection}
          title="Chế độ Bút (Palm Rejection — S-Pen / Apple Pencil)"
          data-testid="palm-rejection-toggle"
          className={`touch-btn flex items-center gap-1 rounded-lg border px-2.5 text-xs font-semibold ${
            palmRejection
              ? 'border-sky-400 bg-sky-600 text-white'
              : ''
          }`}
          style={
            palmRejection
              ? undefined
              : { borderColor: 'var(--border-color)', backgroundColor: 'var(--bg-app)' }
          }
        >
          <PenTool className="h-4 w-4" />
          <span className="hidden lg:inline">Bút</span>
        </button>
        <button
          type="button"
          onClick={toggleTheme}
          title={theme === 'dark' ? 'Chuyển sang Chế độ Ngoài trời (Sunlight)' : 'Chuyển sang Chế độ Tối'}
          data-testid="theme-toggle"
          className="touch-btn flex items-center justify-center rounded-lg border px-2.5 text-xs font-semibold"
          style={{ borderColor: 'var(--border-color)', backgroundColor: 'var(--bg-app)' }}
        >
          {theme === 'dark' ? <Sun className="h-4 w-4 text-amber-400" /> : <Moon className="h-4 w-4 text-slate-900" />}
        </button>
        <a
          href="/plugins/SiteSurveyImporter.rbz"
          download="SiteSurveyImporter.rbz"
          title="Tải Plugin SketchUp (.rbz)"
          className="touch-btn hidden items-center gap-1 rounded-lg border px-2.5 text-xs font-semibold md:flex"
          style={{ borderColor: 'var(--border-color)', backgroundColor: 'var(--bg-app)' }}
        >
          <Download className="h-4 w-4 text-emerald-400" />
          <span>SU .rbz</span>
        </a>
      </div>

      {/* Issues Popover */}
      {showIssues && (
        <div
          className="absolute right-2 top-full z-50 mt-1 w-80 max-w-[92vw] rounded-xl border p-3 shadow-2xl"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
        >
          <div className="mb-2 flex items-center justify-between">
            <span className="text-sm font-bold">Kiểm lỗi thời gian thực</span>
            <button
              type="button"
              onClick={() => setShowIssues(false)}
              className="text-xs opacity-70 hover:opacity-100"
            >
              Đóng
            </button>
          </div>
          {issues.length === 0 ? (
            <p className="text-xs text-emerald-400">
              Không có lỗi kích thước hay xung đột. Bản vẽ đạt chuẩn xuất 0 mm.
            </p>
          ) : (
            <ul className="max-h-60 space-y-1.5 overflow-y-auto text-xs">
              {issues.map((issue) => (
                <li
                  key={issue.id}
                  onClick={() => {
                    if (issue.targetWallId) {
                      setSelected({ kind: 'wall', id: issue.targetWallId });
                      setActiveTab('plan');
                    }
                    setShowIssues(false);
                  }}
                  className={`cursor-pointer rounded-lg border p-2 ${
                    issue.severity === 'error'
                      ? 'border-red-500/50 bg-red-500/10 text-red-400'
                      : 'border-amber-500/50 bg-amber-500/10 text-amber-400'
                  }`}
                >
                  {issue.message}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Add Room Modal */}
      {showAddRoom && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <div
            className="w-full max-w-sm rounded-2xl border p-4 shadow-2xl"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
          >
            <h3 className="mb-3 text-base font-bold">Thêm phòng mới</h3>
            <input
              type="text"
              value={newRoomName}
              onChange={(e) => setNewRoomName(e.target.value)}
              placeholder="Tên phòng (VD: Phòng ngủ 1, Bếp...)"
              className="mb-3 w-full rounded-lg border px-3 py-2.5 text-sm outline-none"
              style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
            />
            <div className="grid grid-cols-2 gap-2">
              {([
                ['rect', 'Hình chữ nhật'],
                ['L', 'Phòng chữ L'],
                ['U', 'Phòng chữ U'],
                ['empty', 'Trống (Vẽ tay)'],
              ] as const).map(([tpl, label]) => (
                <button
                  key={tpl}
                  type="button"
                  onClick={() => {
                    addRoom(tpl, newRoomName.trim() || undefined);
                    setShowAddRoom(false);
                  }}
                  className="touch-btn rounded-xl border px-3 py-2 text-xs font-semibold hover:border-sky-400"
                  style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="mt-3 flex justify-between">
              {project.rooms.length > 1 && activeRoom ? (
                <button
                  type="button"
                  onClick={() => {
                    deleteRoom(activeRoom.roomId);
                    setShowAddRoom(false);
                  }}
                  className="flex items-center gap-1 text-xs font-semibold text-red-400"
                >
                  <Trash2 className="h-3.5 w-3.5" /> Xóa phòng hiện tại
                </button>
              ) : (
                <span />
              )}
              <button
                type="button"
                onClick={() => setShowAddRoom(false)}
                className="rounded-lg px-3 py-1.5 text-xs font-semibold opacity-80"
              >
                Hủy
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Project Manager Modal */}
      {showProjects && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <div
            className="w-full max-w-md rounded-2xl border p-4 shadow-2xl"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
          >
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-base font-bold">Dự án Offline (IndexedDB)</h3>
              <button
                type="button"
                onClick={() => {
                  createNewProject(`Công trình ${new Date().toLocaleDateString('vi-VN')}`);
                  setShowProjects(false);
                }}
                className="rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white"
              >
                + Dự án mới
              </button>
            </div>
            <div className="max-h-72 space-y-2 overflow-y-auto">
              {savedProjects.map((rec) => (
                <div
                  key={rec.projectId}
                  onClick={() => {
                    setProject(rec.data);
                    setShowProjects(false);
                  }}
                  className={`cursor-pointer rounded-xl border p-3 transition ${
                    rec.projectId === project.projectId
                      ? 'border-sky-500 bg-sky-500/10'
                      : ''
                  }`}
                  style={
                    rec.projectId === project.projectId
                      ? undefined
                      : { borderColor: 'var(--border-color)', backgroundColor: 'var(--bg-app)' }
                  }
                >
                  <div className="text-sm font-bold">{rec.data.meta.name}</div>
                  <div className="mt-0.5 text-xs opacity-70">
                    {rec.data.rooms.length} phòng • Cập nhật:{' '}
                    {new Date(rec.updatedAt).toLocaleString('vi-VN')}
                  </div>
                </div>
              ))}
            </div>
            <div className="mt-3 flex justify-end">
              <button
                type="button"
                onClick={() => setShowProjects(false)}
                className="rounded-lg px-4 py-2 text-xs font-semibold"
              >
                Đóng
              </button>
            </div>
          </div>
        </div>
      )}
    </header>
  );
};
