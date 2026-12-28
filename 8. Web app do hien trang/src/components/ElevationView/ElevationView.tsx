import React from 'react';
import { useActiveRoom } from '../../store/useSurveyStore';

export const ElevationView: React.FC = () => {
  const room = useActiveRoom();
  if (!room) return null;
  return (
    <div className="h-full overflow-auto p-4">
      <h2 className="text-base font-bold">Mặt đứng & Ảnh — {room.name}</h2>
      <p className="mt-2 text-xs opacity-70">Sẽ hoàn thiện ở Giai đoạn 2.</p>
    </div>
  );
};
