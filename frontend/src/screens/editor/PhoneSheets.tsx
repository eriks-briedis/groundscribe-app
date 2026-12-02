import type { ArticleRef } from '@/api/articles';
import { Dialog } from '@/ui/Dialog';

import { FileInput } from '../sources/FilePickerButton';
import { PasteDialog } from '../sources/PasteDialog';
import type { ProjectSources } from '../sources/useProjectSources';

import type { ArticleClaimsState } from './claims/useArticleClaims';
import { EditorRail } from './EditorRail';
import type { PhoneMenu } from './usePhoneMenu';

interface PhoneSheetsProps {
  menu: PhoneMenu;
  article: ArticleRef;
  claims: ArticleClaimsState;
  sources: ProjectSources;
}

/** What the menu opens on a phone: the file picker, the pasted text, and the rail as a sheet. */
export function PhoneSheets({ menu, article, claims, sources }: PhoneSheetsProps) {
  return (
    <>
      <FileInput ref={menu.picker} multiple onFiles={sources.add} />
      {menu.pasting ? <PasteDialog onPaste={sources.paste} onClose={menu.stopPasting} /> : null}
      {/* A claim chosen in the sheet opens its evidence, and that takes the sheet's place. */}
      {menu.railOpen && claims.selected === null ? (
        <Dialog open onClose={menu.closeRail} title="Claims and sources" width={520} closeButton>
          <EditorRail article={article} claims={claims} sources={sources} />
        </Dialog>
      ) : null}
    </>
  );
}
