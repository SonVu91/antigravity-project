import { describe, expect, it } from 'vitest';
import { cleanRoomFolderName, groupFilesBySubfolder } from '../folderParser';

describe('folderParser', () => {
  it('cleans numeric prefixes and uppercases room names', () => {
    expect(cleanRoomFolderName('01. Phong Khach - Bep')).toBe('PHONG KHACH - BEP');
    expect(cleanRoomFolderName('02_Phong_Ngu_Master')).toBe('PHONG NGU MASTER');
    expect(cleanRoomFolderName('3) WC Chung')).toBe('WC CHUNG');
  });

  it('groups images by subfolder, filters non-images, and applies natural sorting', () => {
    const mockFiles = [
      { name: 'view10.jpg', type: 'image/jpeg', webkitRelativePath: 'DuAn/02. Phong Ngu/view10.jpg' },
      { name: 'view2.jpg', type: 'image/jpeg', webkitRelativePath: 'DuAn/02. Phong Ngu/view2.jpg' },
      { name: 'Thumbs.db', type: '', webkitRelativePath: 'DuAn/01. Phong Khach/Thumbs.db' },
      { name: 'render1.png', type: 'image/png', webkitRelativePath: 'DuAn/01. Phong Khach/render1.png' },
      { name: 'render2.webp', type: 'image/webp', webkitRelativePath: 'DuAn/10. Ban Cong/render2.webp' },
    ];

    const groups = groupFilesBySubfolder(mockFiles);
    expect(groups.map((g) => g.roomName)).toEqual([
      'PHONG KHACH',
      'PHONG NGU',
      'BAN CONG',
    ]);
    expect(groups[1].files.map((f) => f.name)).toEqual(['view2.jpg', 'view10.jpg']);
    expect(groups[0].files.map((f) => f.name)).toEqual(['render1.png']);
  });
});
