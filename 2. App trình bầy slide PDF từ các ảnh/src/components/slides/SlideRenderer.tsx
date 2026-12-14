import type { PortfolioPage, PortfolioProject, ProjectSettings } from '../../types/portfolio';
import { resolvePageContext } from '../../utils/pageInheritance';
import { getFontPairing, getTheme } from '../../utils/themes';
import { ContentLayouts } from './ContentLayouts';
import { CoverLayouts } from './CoverLayouts';
import { DividerLayouts } from './DividerLayouts';

export interface SlideRendererProps {
  project: PortfolioProject;
  pageIndex: number;
  interactive?: boolean;
  preferThumb?: boolean;
  selectedSlotIndex?: number;
  onSelectSlot?: (slotIndex: number) => void;
  onDropFile?: (slotIndex: number, file: File) => void;
  onPanChange?: (slotIndex: number, offsetX: number, offsetY: number) => void;
  onUpdateSettings?: (patch: Partial<ProjectSettings>) => void;
  onUpdatePage?: (patch: Partial<PortfolioPage>) => void;
}

export function SlideRenderer({
  project,
  pageIndex,
  interactive = false,
  preferThumb = false,
  selectedSlotIndex = 0,
  onSelectSlot,
  onDropFile,
  onPanChange,
  onUpdateSettings,
  onUpdatePage,
}: SlideRendererProps) {
  const page = project.pages[pageIndex];
  if (!page) return null;

  const theme = getTheme(project.settings.theme);
  const fonts = getFontPairing(project.settings.fontPairing);
  const context = resolvePageContext(project.pages, pageIndex, project.settings);

  if (page.type === 'cover') {
    return (
      <CoverLayouts
        page={page}
        settings={project.settings}
        theme={theme}
        fonts={fonts}
        interactive={interactive}
        preferThumb={preferThumb}
        selectedSlotIndex={selectedSlotIndex}
        onSelectSlot={onSelectSlot}
        onDropFile={onDropFile}
        onPanChange={onPanChange}
        onUpdateSettings={onUpdateSettings}
        onUpdatePage={onUpdatePage}
      />
    );
  }

  if (page.type === 'divider') {
    return (
      <DividerLayouts
        page={page}
        settings={project.settings}
        context={context}
        theme={theme}
        fonts={fonts}
        interactive={interactive}
        preferThumb={preferThumb}
        selectedSlotIndex={selectedSlotIndex}
        onSelectSlot={onSelectSlot}
        onDropFile={onDropFile}
        onPanChange={onPanChange}
        onUpdatePage={onUpdatePage}
      />
    );
  }

  return (
    <ContentLayouts
      page={page}
      settings={project.settings}
      context={context}
      theme={theme}
      fonts={fonts}
      interactive={interactive}
      preferThumb={preferThumb}
      selectedSlotIndex={selectedSlotIndex}
      onSelectSlot={onSelectSlot}
      onDropFile={onDropFile}
      onPanChange={onPanChange}
      onUpdatePage={onUpdatePage}
    />
  );
}
