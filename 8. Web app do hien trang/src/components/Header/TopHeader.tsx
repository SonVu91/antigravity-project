import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  Download,
  FolderOpen,
  Layers,
  ListChecks,
  Moon,
  Pencil,
  PenTool,
  Plus,
  Redo2,
  RefreshCw,
  Ruler,
  Search,
  Sun,
  Trash2,
  Undo2,
  X,
  Zap,
} from 'lucide-react';
import { v4 as uuidv4 } from 'uuid';
import { useActiveRoom, useSurveyStore } from '../../store/useSurveyStore';
import { computeRoomNetAreaM2 } from '../../core/geometry';
import { collectUnmeasuredItems } from '../../core/measurement';
import { validateRoom } from '../../core/validator';
import {
  deleteProjectFromDb,
  listProjectsFromDb,
  saveProjectToDb,
  type StoredProjectRecord,
} from '../../core/storage';
import {
  APP_VERSION,
  checkRemoteVersion,
  forceUpdateToLatest,
  type RemoteVersionInfo,
} from '../../core/appVersion';
import type { ProjectData } from '../../core/schema';

export const TopHeader: React.FC = () => {
  const project = useSurveyStore((s) => s.project);
  const activeRoom = useActiveRoom();
  const activeLayer = useSurveyStore((s) => s.activeLayer);
  const palmRejection = useSurveyStore((s) => s.palmRejection);
  const theme = useSurveyStore((s) => s.theme);
  const selectRoom = useSurveyStore((s) => s.selectRoom);
  const addRoom = useSurveyStore((s) => s.addRoom);
  const duplicateActiveRoom = useSurveyStore((s) => s.duplicateActiveRoom);
  const renameRoom = useSurveyStore((s) => s.renameRoom);
  const deleteRoom = useSurveyStore((s) => s.deleteRoom);
  const setActiveLayer = useSurveyStore((s) => s.setActiveLayer);
  const togglePalmRejection = useSurveyStore((s) => s.togglePalmRejection);
  const toggleTheme = useSurveyStore((s) => s.toggleTheme);
  const setSelected = useSurveyStore((s) => s.setSelected);
  const openKeypad = useSurveyStore((s) => s.openKeypad);
  const setActiveTab = useSurveyStore((s) => s.setActiveTab);
  const setProject = useSurveyStore((s) => s.setProject);
  const createNewProject = useSurveyStore((s) => s.createNewProject);
  const updateProjectMeta = useSurveyStore((s) => s.updateProjectMeta);

  const [showIssues, setShowIssues] = useState(false);
  const [showUnmeasured, setShowUnmeasured] = useState(false);
  const [updateInfo, setUpdateInfo] = useState<RemoteVersionInfo | null>(null);
  const [versionStatus, setVersionStatus] = useState<'idle' | 'checking' | 'latest'>('idle');

  useEffect(() => {
    const onUpdate = (e: Event) => {
      const detail = (e as CustomEvent<RemoteVersionInfo>).detail;
      if (detail) setUpdateInfo(detail);
    };
    window.addEventListener('ssp:update-available', onUpdate);
    return () => window.removeEventListener('ssp:update-available', onUpdate);
  }, []);

  const handleVersionTap = async () => {
    if (updateInfo) {
      await forceUpdateToLatest(updateInfo.buildId);
      return;
    }
    setVersionStatus('checking');
    const res = await checkRemoteVersion();
    if (res?.hasUpdate) {
      await forceUpdateToLatest(res.remote.buildId);
      return;
    }
    setVersionStatus('latest');
    setTimeout(() => setVersionStatus('idle'), 2000);
  };

  // Room Manager state
  const [showRoomsModal, setShowRoomsModal] = useState(false);
  const [newRoomName, setNewRoomName] = useState('');
  const [editingRoomId, setEditingRoomId] = useState<string | null>(null);
  const [editingRoomName, setEditingRoomName] = useState('');
  const [confirmDeleteRoomId, setConfirmDeleteRoomId] = useState<string | null>(null);

  // Project Manager state
  const [showProjects, setShowProjects] = useState(false);
  const [savedProjects, setSavedProjects] = useState<StoredProjectRecord[]>([]);
  const [projectSearch, setProjectSearch] = useState('');
  const [showNewProjForm, setShowNewProjForm] = useState(false);
  const [newProjName, setNewProjName] = useState('');
  const [newProjClient, setNewProjClient] = useState('');
  const [newProjAddress, setNewProjAddress] = useState('');
  const [editingProjId, setEditingProjId] = useState<string | null>(null);
  const [editProjName, setEditProjName] = useState('');
  const [editProjClient, setEditProjClient] = useState('');
  const [editProjAddress, setEditProjAddress] = useState('');
  const [confirmDeleteProjId, setConfirmDeleteProjId] = useState<string | null>(null);

  const areaM2 = useMemo(
    () => (activeRoom ? computeRoomNetAreaM2(activeRoom) : 0),
    [activeRoom]
  );
  const issues = useMemo(
    () => (activeRoom ? validateRoom(activeRoom) : []),
    [activeRoom]
  );
  const unmeasuredItems = useMemo(
    () => (activeRoom ? collectUnmeasuredItems(activeRoom) : []),
    [activeRoom]
  );
  const errorCount = issues.filter((i) => i.severity === 'error').length;

  const handleUndo = () => useSurveyStore.temporal.getState().undo();
  const handleRedo = () => useSurveyStore.temporal.getState().redo();

  const refreshProjects = async () => {
    const list = await listProjectsFromDb();
    setSavedProjects(list);
  };

  const openProjectList = async () => {
    await saveProjectToDb(project);
    await refreshProjects();
    setProjectSearch('');
    setShowNewProjForm(false);
    setEditingProjId(null);
    setConfirmDeleteProjId(null);
    setShowProjects(true);
  };

  const handleCreateProject = async () => {
    const name = newProjName.trim() || `Công trình ${new Date().toLocaleDateString('vi-VN')}`;
    createNewProject({
      name,
      client: newProjClient.trim(),
      address: newProjAddress.trim(),
    });
    setNewProjName('');
    setNewProjClient('');
    setNewProjAddress('');
    setShowNewProjForm(false);
    setShowProjects(false);
  };

  const handleSaveProjectEdit = async (rec: StoredProjectRecord) => {
    const nextName = editProjName.trim() || rec.data.meta.name;
    const updatedData: ProjectData = {
      ...rec.data,
      meta: {
        ...rec.data.meta,
        name: nextName,
        client: editProjClient.trim(),
        address: editProjAddress.trim(),
      },
    };
    await saveProjectToDb(updatedData);
    if (rec.projectId === project.projectId) {
      updateProjectMeta({
        name: nextName,
        client: editProjClient.trim(),
        address: editProjAddress.trim(),
      });
    }
    setEditingProjId(null);
    await refreshProjects();
  };

  const handleDuplicateProject = async (rec: StoredProjectRecord) => {
    const cloned: ProjectData = JSON.parse(JSON.stringify(rec.data));
    cloned.projectId = uuidv4();
    cloned.meta.name = `${rec.data.meta.name} (Bản sao)`;
    await saveProjectToDb(cloned);
    await refreshProjects();
  };

  const handleDeleteProject = async (projectId: string) => {
    await deleteProjectFromDb(projectId);
    setConfirmDeleteProjId(null);
    const remaining = await listProjectsFromDb();
    setSavedProjects(remaining);
    if (projectId === project.projectId) {
      if (remaining.length > 0) {
        setProject(remaining[0].data);
      } else {
        createNewProject(`Công trình ${new Date().toLocaleDateString('vi-VN')}`);
        await refreshProjects();
      }
    }
  };

  const filteredProjects = savedProjects.filter((rec) => {
    const q = projectSearch.trim().toLowerCase();
    if (!q) return true;
    return (
      rec.data.meta.name.toLowerCase().includes(q) ||
      (rec.data.meta.client || '').toLowerCase().includes(q) ||
      (rec.data.meta.address || '').toLowerCase().includes(q)
    );
  });

  return (
    <header
      className="relative z-30 flex shrink-0 flex-wrap items-center justify-between gap-1.5 border-b px-2 py-1 sm:gap-2 sm:px-3 sm:py-1.5"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-color)',
      }}
    >
      {/* Left: Project Manager + Room Selector + Room Manager */}
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          onClick={openProjectList}
          data-testid="open-projects-btn"
          title="Quản lý dự án (Đổi tên, Sửa, Xóa, Tạo mới)"
          className="touch-btn flex items-center gap-1.5 rounded-lg border px-2.5 text-xs font-semibold hover:border-sky-400"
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
          className="h-[44px] max-w-[145px] rounded-lg border px-2 text-sm font-semibold outline-none sm:max-w-[190px]"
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
            setEditingRoomId(null);
            setConfirmDeleteRoomId(null);
            setShowRoomsModal(true);
          }}
          data-testid="manage-rooms-btn"
          title="Quản lý danh sách phòng (Thêm, Đổi tên, Nhân bản, Xóa)"
          className="touch-btn flex items-center justify-center gap-1 rounded-lg bg-sky-600 px-2.5 text-xs font-semibold text-white active:scale-95"
        >
          <ListChecks className="h-4 w-4" />
          <span className="hidden sm:inline">Phòng ({project.rooms.length})</span>
        </button>
      </div>

      {/* Center: Validator Badge + Architecture/MEP Layer Switch */}
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          onClick={() => {
            setShowUnmeasured(false);
            setShowIssues((v) => !v);
          }}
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

        {unmeasuredItems.length > 0 && (
          <button
            type="button"
            onClick={() => {
              setShowIssues(false);
              setShowUnmeasured((v) => !v);
            }}
            data-testid="unmeasured-badge"
            title="Danh sách kích thước chưa đo thực tế (~ mờ)"
            className="touch-btn flex items-center gap-1 rounded-lg border border-amber-500/70 bg-amber-500/15 px-2.5 text-xs font-bold text-amber-400"
          >
            <Ruler className="h-3.5 w-3.5" />
            <span>Còn {unmeasuredItems.length} số chưa đo</span>
          </button>
        )}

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
              activeLayer === 'architecture' ? 'bg-sky-600 text-white' : 'opacity-75'
            }`}
          >
            <Layers className="h-3.5 w-3.5" />
            <span>Hiện trạng</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveLayer('mep')}
            className={`flex h-full items-center gap-1 rounded-md px-2.5 text-xs font-semibold transition ${
              activeLayer === 'mep' ? 'bg-amber-600 text-white' : 'opacity-75'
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
            palmRejection ? 'border-sky-400 bg-sky-600 text-white' : ''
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
        <button
          type="button"
          onClick={handleVersionTap}
          data-testid="version-update-btn"
          title={
            updateInfo
              ? `Có bản mới v${updateInfo.version} — Bấm để cập nhật ngay`
              : `Phiên bản v${APP_VERSION} — Bấm để kiểm tra & nạp bản mới nhất`
          }
          className={`touch-btn flex items-center gap-1 rounded-lg border px-2 text-[11px] font-bold transition ${
            updateInfo ? 'animate-pulse border-emerald-400 bg-emerald-600 text-white' : ''
          }`}
          style={
            updateInfo
              ? undefined
              : { borderColor: 'var(--border-color)', backgroundColor: 'var(--bg-app)' }
          }
        >
          <RefreshCw className={`h-3.5 w-3.5 ${versionStatus === 'checking' ? 'animate-spin text-sky-400' : updateInfo ? 'text-white' : 'text-sky-400'}`} />
          <span>
            {updateInfo
              ? `Cập nhật v${updateInfo.version}`
              : versionStatus === 'latest'
                ? `v${APP_VERSION} ✓`
                : `v${APP_VERSION}`}
          </span>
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
            <button type="button" onClick={() => setShowIssues(false)} className="text-xs opacity-70 hover:opacity-100">
              Đóng
            </button>
          </div>
          {issues.length === 0 ? (
            <p className="text-xs text-emerald-400">Không có lỗi kích thước hay xung đột. Bản vẽ đạt chuẩn xuất 0 mm.</p>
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

      {/* Unmeasured Checklist Popover */}
      {showUnmeasured && (
        <div
          data-testid="unmeasured-popover"
          className="absolute right-2 top-full z-50 mt-1 w-80 max-w-[92vw] rounded-xl border p-3 shadow-2xl"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
        >
          <div className="mb-2 flex items-center justify-between">
            <span className="text-sm font-bold text-amber-400">
              Còn {unmeasuredItems.length} số chưa đo (~ mờ)
            </span>
            <button
              type="button"
              onClick={() => setShowUnmeasured(false)}
              className="text-xs opacity-70 hover:opacity-100"
            >
              Đóng
            </button>
          </div>
          <p className="mb-2 text-[11px] opacity-70">
            Chạm từng mục để nhảy thẳng tới Keypad nhập số đo thực tế:
          </p>
          <ul className="max-h-64 space-y-1.5 overflow-y-auto text-xs">
            {unmeasuredItems.map((item) => (
              <li
                key={item.id}
                onClick={() => {
                  setActiveTab('plan');
                  setActiveLayer(item.category === 'mep' ? 'mep' : 'architecture');
                  if (item.selectKind === 'wall' && item.wallId) {
                    setSelected({ kind: 'wall', id: item.wallId });
                  } else if (item.selectKind === 'opening' && item.itemId && item.wallId) {
                    setSelected({ kind: 'opening', id: item.itemId, wallId: item.wallId });
                  } else if (item.selectKind === 'column' && item.itemId) {
                    setSelected({ kind: 'column', id: item.itemId });
                  } else if (item.selectKind === 'mep' && item.itemId) {
                    setSelected({ kind: 'mep', id: item.itemId, wallId: item.wallId });
                  }
                  openKeypad(item.keypad);
                  setShowUnmeasured(false);
                }}
                className="cursor-pointer rounded-lg border border-amber-500/40 bg-amber-500/10 p-2 text-amber-300 hover:border-amber-400"
              >
                {item.label}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Full Room Manager Modal */}
      {showRoomsModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-3"
          onClick={() => setShowRoomsModal(false)}
        >
          <div
            data-testid="rooms-manager-modal"
            onClick={(e) => e.stopPropagation()}
            className="flex max-h-[88vh] w-full max-w-md flex-col rounded-2xl border p-4 shadow-2xl"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
          >
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-base font-bold">Quản lý Phòng ({project.rooms.length})</h3>
              <button
                type="button"
                onClick={() => setShowRoomsModal(false)}
                className="rounded-lg p-1.5 opacity-70 hover:opacity-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {/* Room list */}
            <div className="mb-3 max-h-64 space-y-2 overflow-y-auto pr-0.5">
              {project.rooms.map((r) => {
                const rArea = computeRoomNetAreaM2(r);
                const isCur = r.roomId === activeRoom?.roomId;
                const isEditing = editingRoomId === r.roomId;
                const isConfirmDel = confirmDeleteRoomId === r.roomId;

                return (
                  <div
                    key={r.roomId}
                    className={`rounded-xl border p-2.5 transition ${
                      isCur ? 'border-sky-500 bg-sky-500/10' : ''
                    }`}
                    style={
                      isCur
                        ? undefined
                        : { backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }
                    }
                  >
                    {isEditing ? (
                      <div className="flex items-center gap-1.5">
                        <input
                          type="text"
                          autoFocus
                          value={editingRoomName}
                          onChange={(e) => setEditingRoomName(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' && editingRoomName.trim()) {
                              renameRoom(r.roomId, editingRoomName.trim());
                              setEditingRoomId(null);
                            }
                          }}
                          data-testid="rename-room-input"
                          className="flex-1 rounded-lg border px-2.5 py-1.5 text-sm outline-none"
                          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                        />
                        <button
                          type="button"
                          onClick={() => {
                            if (editingRoomName.trim()) renameRoom(r.roomId, editingRoomName.trim());
                            setEditingRoomId(null);
                          }}
                          data-testid="save-room-name-btn"
                          className="rounded-lg bg-emerald-600 p-2 text-white"
                        >
                          <Check className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditingRoomId(null)}
                          className="rounded-lg border p-2"
                          style={{ borderColor: 'var(--border-color)' }}
                        >
                          <X className="h-4 w-4" />
                        </button>
                      </div>
                    ) : isConfirmDel ? (
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <span className="font-semibold text-red-400">Xóa phòng "{r.name}"?</span>
                        <div className="flex gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              deleteRoom(r.roomId);
                              setConfirmDeleteRoomId(null);
                            }}
                            className="rounded-lg bg-red-600 px-3 py-1.5 font-bold text-white"
                          >
                            Xóa
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteRoomId(null)}
                            className="rounded-lg border px-2.5 py-1.5"
                            style={{ borderColor: 'var(--border-color)' }}
                          >
                            Hủy
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex items-center justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            selectRoom(r.roomId);
                            setShowRoomsModal(false);
                          }}
                          className="min-w-0 flex-1 text-left"
                        >
                          <div className="truncate text-sm font-bold">{r.name}</div>
                          <div className="text-[11px] opacity-70">
                            {rArea.toFixed(2)} m² • {r.walls.length} tường • Trần {r.ceilingHeight} mm
                          </div>
                        </button>
                        <div className="flex shrink-0 items-center gap-1">
                          <button
                            type="button"
                            title="Đổi tên phòng"
                            data-testid={`edit-room-${r.roomId}`}
                            onClick={() => {
                              setEditingRoomId(r.roomId);
                              setEditingRoomName(r.name);
                            }}
                            className="rounded-lg border p-2 hover:border-sky-400"
                            style={{ borderColor: 'var(--border-color)' }}
                          >
                            <Pencil className="h-3.5 w-3.5 text-sky-400" />
                          </button>
                          <button
                            type="button"
                            title="Nhân bản phòng"
                            onClick={() => {
                              selectRoom(r.roomId);
                              duplicateActiveRoom();
                            }}
                            className="rounded-lg border p-2 hover:border-sky-400"
                            style={{ borderColor: 'var(--border-color)' }}
                          >
                            <Copy className="h-3.5 w-3.5" />
                          </button>
                          {project.rooms.length > 1 && (
                            <button
                              type="button"
                              title="Xóa phòng"
                              onClick={() => setConfirmDeleteRoomId(r.roomId)}
                              className="rounded-lg border border-red-500/40 p-2 text-red-400 hover:bg-red-500/15"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Add new room section */}
            <div className="border-t pt-3" style={{ borderColor: 'var(--border-color)' }}>
              <div className="mb-2 text-xs font-bold opacity-75">+ Thêm phòng mới</div>
              <input
                type="text"
                value={newRoomName}
                onChange={(e) => setNewRoomName(e.target.value)}
                placeholder="Tên phòng (VD: Phòng khách, Phòng ngủ 1, Bếp...)"
                className="mb-2 w-full rounded-lg border px-3 py-2 text-sm outline-none"
                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
              />
              <div className="grid grid-cols-2 gap-1.5">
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
                      setShowRoomsModal(false);
                    }}
                    className="rounded-xl border px-3 py-2 text-xs font-semibold hover:border-sky-400"
                    style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
                  >
                    + {label}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Full Project Manager Modal */}
      {showProjects && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-3"
          onClick={() => setShowProjects(false)}
        >
          <div
            data-testid="projects-manager-modal"
            onClick={(e) => e.stopPropagation()}
            className="flex max-h-[88vh] w-full max-w-lg flex-col rounded-2xl border p-4 shadow-2xl"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
          >
            <div className="mb-3 flex items-center justify-between gap-2">
              <h3 className="text-base font-bold">Quản lý Dự án Offline ({savedProjects.length})</h3>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setShowNewProjForm((v) => !v);
                    setNewProjName('');
                    setNewProjClient('');
                    setNewProjAddress('');
                  }}
                  data-testid="toggle-new-project-btn"
                  className="flex items-center gap-1 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white"
                >
                  <Plus className="h-3.5 w-3.5" /> Dự án mới
                </button>
                <button
                  type="button"
                  onClick={() => setShowProjects(false)}
                  className="rounded-lg p-1.5 opacity-70 hover:opacity-100"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
            </div>

            {/* Inline Create New Project Form */}
            {showNewProjForm && (
              <div
                className="mb-3 space-y-2 rounded-xl border border-sky-500/50 p-3 text-xs"
                style={{ backgroundColor: 'var(--bg-app)' }}
              >
                <div className="font-bold text-sky-400">Tạo công trình mới</div>
                <input
                  type="text"
                  autoFocus
                  value={newProjName}
                  onChange={(e) => setNewProjName(e.target.value)}
                  placeholder="Tên công trình (VD: Căn hộ 1205 - Vinhomes)..."
                  data-testid="new-project-name-input"
                  className="w-full rounded-lg border px-2.5 py-2 text-sm outline-none"
                  style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                />
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="text"
                    value={newProjClient}
                    onChange={(e) => setNewProjClient(e.target.value)}
                    placeholder="Tên khách hàng"
                    className="rounded-lg border px-2.5 py-1.5 outline-none"
                    style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                  />
                  <input
                    type="text"
                    value={newProjAddress}
                    onChange={(e) => setNewProjAddress(e.target.value)}
                    placeholder="Địa chỉ"
                    className="rounded-lg border px-2.5 py-1.5 outline-none"
                    style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                  />
                </div>
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setShowNewProjForm(false)}
                    className="rounded-lg px-3 py-1.5 opacity-75"
                  >
                    Hủy
                  </button>
                  <button
                    type="button"
                    onClick={handleCreateProject}
                    data-testid="confirm-create-project-btn"
                    className="rounded-lg bg-emerald-600 px-4 py-1.5 font-bold text-white"
                  >
                    Tạo dự án
                  </button>
                </div>
              </div>
            )}

            {/* Search bar */}
            <div className="relative mb-2.5">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 opacity-50" />
              <input
                type="text"
                value={projectSearch}
                onChange={(e) => setProjectSearch(e.target.value)}
                placeholder="Tìm theo tên công trình, khách hàng, địa chỉ..."
                className="w-full rounded-xl border py-2 pl-9 pr-3 text-xs outline-none"
                style={{ backgroundColor: 'var(--bg-app)', borderColor: 'var(--border-color)' }}
              />
            </div>

            {/* Project list */}
            <div className="flex-1 space-y-2 overflow-y-auto pr-0.5">
              {filteredProjects.map((rec) => {
                const isActive = rec.projectId === project.projectId;
                const isEditing = editingProjId === rec.projectId;
                const isConfirmDel = confirmDeleteProjId === rec.projectId;

                return (
                  <div
                    key={rec.projectId}
                    className={`rounded-xl border p-3 transition ${
                      isActive ? 'border-sky-500 bg-sky-500/10' : ''
                    }`}
                    style={
                      isActive
                        ? undefined
                        : { borderColor: 'var(--border-color)', backgroundColor: 'var(--bg-app)' }
                    }
                  >
                    {isEditing ? (
                      <div className="space-y-2 text-xs">
                        <input
                          type="text"
                          autoFocus
                          value={editProjName}
                          onChange={(e) => setEditProjName(e.target.value)}
                          placeholder="Tên công trình"
                          data-testid="edit-project-name-input"
                          className="w-full rounded-lg border px-2.5 py-1.5 text-sm font-bold outline-none"
                          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                        />
                        <div className="grid grid-cols-2 gap-1.5">
                          <input
                            type="text"
                            value={editProjClient}
                            onChange={(e) => setEditProjClient(e.target.value)}
                            placeholder="Khách hàng"
                            className="rounded-lg border px-2 py-1.5 outline-none"
                            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                          />
                          <input
                            type="text"
                            value={editProjAddress}
                            onChange={(e) => setEditProjAddress(e.target.value)}
                            placeholder="Địa chỉ"
                            className="rounded-lg border px-2 py-1.5 outline-none"
                            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-color)' }}
                          />
                        </div>
                        <div className="flex justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => setEditingProjId(null)}
                            className="rounded-lg border px-3 py-1"
                            style={{ borderColor: 'var(--border-color)' }}
                          >
                            Hủy
                          </button>
                          <button
                            type="button"
                            onClick={() => handleSaveProjectEdit(rec)}
                            data-testid="save-project-edit-btn"
                            className="rounded-lg bg-emerald-600 px-3 py-1 font-bold text-white"
                          >
                            Lưu
                          </button>
                        </div>
                      </div>
                    ) : isConfirmDel ? (
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <span className="font-semibold text-red-400">
                          Xóa vĩnh viễn "{rec.data.meta.name}"?
                        </span>
                        <div className="flex gap-1.5">
                          <button
                            type="button"
                            onClick={() => handleDeleteProject(rec.projectId)}
                            data-testid="confirm-delete-project-btn"
                            className="rounded-lg bg-red-600 px-3 py-1.5 font-bold text-white"
                          >
                            Xóa
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteProjId(null)}
                            className="rounded-lg border px-2.5 py-1.5"
                            style={{ borderColor: 'var(--border-color)' }}
                          >
                            Hủy
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex items-center justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            setProject(rec.data);
                            setShowProjects(false);
                          }}
                          className="min-w-0 flex-1 text-left"
                        >
                          <div className="truncate text-sm font-bold">
                            {rec.data.meta.name}
                            {isActive && (
                              <span className="ml-1.5 rounded bg-sky-600 px-1.5 py-0.5 text-[10px] text-white">
                                Đang mở
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 text-[11px] opacity-70">
                            {rec.data.rooms.length} phòng
                            {rec.data.meta.client ? ` • KH: ${rec.data.meta.client}` : ''} •{' '}
                            {new Date(rec.updatedAt).toLocaleString('vi-VN')}
                          </div>
                        </button>
                        <div className="flex shrink-0 items-center gap-1">
                          <button
                            type="button"
                            title="Đổi tên / Sửa thông tin"
                            data-testid={`edit-project-${rec.projectId}`}
                            onClick={() => {
                              setEditingProjId(rec.projectId);
                              setEditProjName(rec.data.meta.name);
                              setEditProjClient(rec.data.meta.client || '');
                              setEditProjAddress(rec.data.meta.address || '');
                            }}
                            className="rounded-lg border p-2 hover:border-sky-400"
                            style={{ borderColor: 'var(--border-color)' }}
                          >
                            <Pencil className="h-3.5 w-3.5 text-sky-400" />
                          </button>
                          <button
                            type="button"
                            title="Nhân bản dự án"
                            onClick={() => handleDuplicateProject(rec)}
                            className="rounded-lg border p-2 hover:border-sky-400"
                            style={{ borderColor: 'var(--border-color)' }}
                          >
                            <Copy className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            title="Xóa dự án"
                            data-testid={`delete-project-${rec.projectId}`}
                            onClick={() => setConfirmDeleteProjId(rec.projectId)}
                            className="rounded-lg border border-red-500/40 p-2 text-red-400 hover:bg-red-500/15"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
              {filteredProjects.length === 0 && (
                <div className="py-6 text-center text-xs opacity-60">Không tìm thấy dự án nào phù hợp.</div>
              )}
            </div>
          </div>
        </div>
      )}
    </header>
  );
};
