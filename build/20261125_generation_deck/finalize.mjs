import fs from "node:fs/promises";
import {fileURLToPath} from "node:url";
import path from "node:path";
import {finalizePresentation} from "file:///C:/Users/dokuk/.codex/plugins/cache/openai-primary-runtime/presentations/26.1119.11507/skills/presentations/container_tools/artifact_tool_utils.mjs";
const here=path.dirname(fileURLToPath(import.meta.url));
const base=path.resolve(here,"../..");
const finalPath=path.join(base,"docs/research_records/2026-11-25/generation_trajectories/世代別の探索推移_スライド14-15.pptx");
await fs.mkdir(path.dirname(finalPath),{recursive:true});
const checks="C:/Users/dokuk/.codex/plugins/cache/openai-primary-runtime/presentations/26.1119.11507/skills/presentations/container_tools/";
try {
const result=await finalizePresentation({
 workspaceDir:base,candidatePath:path.join(here,"portable.pptx"),finalPath,
 explicitTotalSlideCount:2,requiredNativeTableOwnerSlides:[],requiredNativeChartOwnerSlides:[1,2],
 requiredEmbeddedWorkbookChartOwnerSlides:[1,2],nativeChartTargetApplication:"powerpoint",
 materializeLiteralChartWorkbooks:true,verifyArtifactToolImport:true,
 pythonExecutable:"C:/Users/dokuk/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe",
 integrityValidatorPath:checks+"inspect_presentation_package_integrity.py",layoutValidatorPath:checks+"inspect_presentation_layout_geometry.py",
 layoutArgs:["--expected-slide-size-emu","9144000,6858000","--expected-slide-count","2"],
 receiptPath:path.join(here,"final-validation.json"),
});
console.log(result.finalPath,result.finalSha256,result.nativeQuantitativeCharts.report.passed,result.firstPartyImport.passed);
} catch (e){ console.log(e.message,e.validator??"",e.report??"",e.cause??"");process.exitCode=1; }
