import React from 'react';
import { useActiveRoom } from '../../store/useSurveyStore';

export const ReportPreview: React.FC = () => {
  const room = useActiveRoom();
  if (!room) return null;
  return (
    <div className="h-full overflow-auto p-4">
      <h2 className="text-base font-bold">Xuất file & Phiếu A4 — {room.name}</h2>
      <p className="mt-2 text-xs opacity-70">Sẽ hoàn thiện ở Giai đoạn 3.</p>
    </div>
  );
};
