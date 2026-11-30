import fs from 'node:fs/promises';
import {finalizePresentation} from 'file:///C:/Users/dokuk/.codex/plugins/cache/openai-primary-runtime/presentations/26.1119.11507/skills/presentations/container_tools/artifact_tool_utils.mjs';
const base="C:/Users/dokuk/Documents/研究室/CS21_2026_code", final="C:/Users/dokuk/Documents/研究室/CS21_2026_code/docs/research_records/2026-11-24/mtg_slides/2026_11_24_班ミーティング_吉岡_研究進捗.pptx", tables=[15,17,18,19,20,23,25];
await fs.mkdir(new URL('.',new URL('file:///'+final)),{recursive:true});
try {
  const r=await finalizePresentation({
    workspaceDir:base, candidatePath:base+'/build/20261124_mt_update/presentation_ready.pptx',
    finalPath:final,pythonExecutable:'C:/Users/dokuk/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe',
    integrityValidatorPath:'C:/Users/dokuk/.codex/plugins/cache/openai-primary-runtime/presentations/26.1119.11507/skills/presentations/container_tools/inspect_presentation_package_integrity.py',
    layoutValidatorPath:'C:/Users/dokuk/.codex/plugins/cache/openai-primary-runtime/presentations/26.1119.11507/skills/presentations/container_tools/inspect_presentation_layout_geometry.py',
    layoutArgs:['--expected-slide-size-emu','9144000,6858000','--expected-slide-count','33',...tables.flatMap(s=>['--require-native-table-slide',String(s)])],
    requiredNativeTableOwnerSlides:tables,requiredNativeChartOwnerSlides:[26],requiredEmbeddedWorkbookChartOwnerSlides:[26],
    nativeChartTargetApplication:'powerpoint',materializeLiteralChartWorkbooks:true,verifyArtifactToolImport:true,
    receiptPath:base+'/build/20261124_mt_update/final-validation.json'
  });console.log(JSON.stringify(r));
} catch(e) {console.log(e.message,e.validator??'',e.report??'',e.cause??'');process.exitCode=1;}
