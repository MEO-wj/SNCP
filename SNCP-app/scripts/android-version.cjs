// 只修改运行器的临时工作树。重跑同一次构建保持编号，新运行自动递增。
const fs = require('node:fs');
const config = JSON.parse(fs.readFileSync('app.json', 'utf8'));
const { expo } = config;
const input = process.env.INPUT_VERSION?.trim();
const version = (process.env.GITHUB_REF_TYPE === 'tag' ? process.env.GITHUB_REF_NAME : input || expo.version)
  .replace(/^v/, '');
if (!/^\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?$/.test(version)) {
  throw new Error('版本号需符合 1.5.0 或 1.5.0-beta.1 格式');
}
const run = Number(process.env.GITHUB_RUN_NUMBER);
const code = 102 + run;
if (!Number.isSafeInteger(run) || run <= 0 || code > 2100000000 || code <= expo.android.versionCode) {
  throw new Error('构建号必须高于 app.json 中的基准值，请检查工作流编号和偏移量');
}
expo.version = version;
expo.android.versionCode = code;
fs.writeFileSync('app.json', JSON.stringify(config, null, 2) + '\n');
console.log('APK_VERSION=' + version);
console.log('APK_BUILD=' + code);
