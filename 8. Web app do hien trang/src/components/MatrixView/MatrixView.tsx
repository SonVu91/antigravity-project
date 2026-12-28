import React from 'react';
import { useActiveRoom } from '../../store/useSurveyStore';
import { getWallLengthMm } from '../../core/geometry';

export const MatrixView: React.FC = () => {
  const room = useActiveRoom();
  if (!room) return null;
  return (
    <div className="h-full overflow-auto p-4">
      <h2 className="mb-3 text-base font-bold">Ma trận kích thước — {room.name}</h2>
      <p className="text-xs opacity-70">Đang hiển thị {room.walls.length} tường (sẽ mở rộng chỉnh sửa nhanh ở GĐ 2).</p>
      <div className="mt-3 space-y-2">
        {room.walls.map((w) => (
          <div key={w.id} className="rounded-lg border p-2 text-xs" style={{ borderColor: 'var(--border-color)' }}>
            Tường {w.label}: {getWallLengthMm(room, w)} mm (dày {w.thickness} mm)
          </div>
        ))}
      </div>
    </div>
  );
};
