import { execSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const projectRoot = process.cwd();
const monorepoRoot = path.resolve(projectRoot, "..");
const targetDir = path.join(monorepoRoot, "interior-studio");
const apiDir = path.join(projectRoot, "src", "app", "api");
const hiddenApiDir = path.join(projectRoot, "src", "app", "_api_static_skip");
const outDir = path.join(projectRoot, "out");
const pkg = JSON.parse(fs.readFileSync(path.join(projectRoot, "package.json"), "utf8"));

let movedApi = false;
try {
  // Next.js static export (output: "export") does not include server Route Handlers.
  // Temporarily hide src/app/api during static export and restore it immediately afterward.
  if (fs.existsSync(apiDir)) {
    fs.renameSync(apiDir, hiddenApiDir);
    movedApi = true;
  }

  fs.rmSync(outDir, { recursive: true, force: true });
  fs.rmSync(path.join(projectRoot, ".next"), { recursive: true, force: true });

  execSync("npx.cmd next build", {
    cwd: projectRoot,
    stdio: "inherit",
    env: {
      ...process.env,
      NEXT_PUBLIC_STATIC_EXPORT: "true",
    },
  });

  if (!fs.existsSync(outDir)) {
    throw new Error("Không tìm thấy thư mục out/ sau khi build static export.");
  }

  fs.rmSync(targetDir, { recursive: true, force: true });
  fs.cpSync(outDir, targetDir, { recursive: true });

  const buildId = `${pkg.version}-${Date.now()}`;
  const versionInfo = {
    name: pkg.name,
    version: pkg.version,
    buildId,
    builtAt: new Date().toISOString(),
    url: "https://sonvu91.github.io/antigravity-project/interior-studio/",
  };

  fs.writeFileSync(
    path.join(targetDir, "version.json"),
    JSON.stringify(versionInfo, null, 2) + "\n",
    "utf8"
  );
  fs.writeFileSync(path.join(targetDir, ".nojekyll"), "", "utf8");

  console.log(`\n[build:pages] Đã đóng gói bản GitHub Pages vào: ${targetDir}`);
  console.log(`[build:pages] version=${pkg.version} buildId=${buildId}`);
} finally {
  if (movedApi && fs.existsSync(hiddenApiDir)) {
    fs.renameSync(hiddenApiDir, apiDir);
  }
}
