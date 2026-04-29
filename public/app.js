const regions = [
  ["中国大陆", "CN"],
  ["中国香港", "HK"],
  ["中国澳门", "MO"],
  ["中国台湾", "TW"],
  ["美国", "US"],
  ["加拿大", "CA"],
  ["英国", "GB"],
  ["欧盟", "EU"],
  ["德国", "DE"],
  ["法国", "FR"],
  ["意大利", "IT"],
  ["西班牙", "ES"],
  ["日本", "JP"],
  ["韩国", "KR"],
  ["新加坡", "SG"],
  ["澳大利亚", "AU"],
  ["印度", "IN"],
  ["巴西", "BR"],
  ["全球", "GLOBAL"],
];

const languages = [
  ["中文（简体）", "zh-CN"],
  ["中文（繁体）", "zh-TW"],
  ["英语", "en"],
  ["日语", "ja"],
  ["韩语", "ko"],
  ["法语", "fr"],
  ["德语", "de"],
  ["西班牙语", "es"],
  ["意大利语", "it"],
  ["葡萄牙语", "pt"],
  ["俄语", "ru"],
  ["阿拉伯语", "ar"],
  ["印地语", "hi"],
];

const form = document.querySelector("#uploadForm");
const statusNode = document.querySelector("#status");
const regionSearch = document.querySelector("#regionSearch");
const regionName = document.querySelector("#regionName");
const regionCode = document.querySelector("#regionCode");
const regionOptions = document.querySelector("#regionOptions");
const languageOptions = document.querySelector("#languageOptions");
const protocolList = document.querySelector("#protocolList");
const protocolTemplate = document.querySelector("#protocolTemplate");
const addProtocolButton = document.querySelector("#addProtocol");
const captchaToken = document.querySelector("#captchaToken");
const captchaAnswer = document.querySelector("#captchaAnswer");
const refreshCaptchaButton = document.querySelector("#refreshCaptcha");
const maxFileBytes = 20 * 1024 * 1024;

function optionLabel(name, code) {
  return `${name} / ${code}`;
}

function fillOptions(target, source) {
  target.innerHTML = source.map(([name, code]) => `<option value="${optionLabel(name, code)}"></option>`).join("");
}

function resolveChoice(value, source) {
  const normalized = value.trim().toLowerCase();
  return source.find(([name, code]) => {
    return (
      optionLabel(name, code).toLowerCase() === normalized ||
      name.toLowerCase() === normalized ||
      code.toLowerCase() === normalized
    );
  });
}

function setStatus(message, type = "") {
  statusNode.textContent = message;
  statusNode.className = type;
}

function humanSize(size) {
  return `${Math.round(size / 1024 / 1024)}MB`;
}

function syncRegion() {
  const match = resolveChoice(regionSearch.value, regions);
  regionName.value = match ? match[0] : "";
  regionCode.value = match ? match[1] : "";
}

function syncLanguage(card) {
  const input = card.querySelector(".language-search");
  const name = card.querySelector(".language-name");
  const code = card.querySelector(".language-code");
  const match = resolveChoice(input.value, languages);
  name.value = match ? match[0] : "";
  code.value = match ? match[1] : "";
}

function addProtocol() {
  const fragment = protocolTemplate.content.cloneNode(true);
  const card = fragment.querySelector(".protocol-card");
  const removeButton = fragment.querySelector(".remove-protocol");
  const languageSearch = fragment.querySelector(".language-search");

  removeButton.addEventListener("click", () => {
    if (protocolList.children.length > 1) {
      card.remove();
    }
  });

  languageSearch.addEventListener("input", () => syncLanguage(card));
  languageSearch.addEventListener("change", () => syncLanguage(card));
  protocolList.append(fragment);
}

function validateChoices() {
  syncRegion();
  if (!regionCode.value) {
    setStatus("请选择列表中的服务地区。", "error");
    regionSearch.focus();
    return false;
  }

  const cards = [...protocolList.querySelectorAll(".protocol-card")];
  for (const card of cards) {
    syncLanguage(card);
    const languageCode = card.querySelector(".language-code");
    const languageSearch = card.querySelector(".language-search");
    if (!languageCode.value) {
      setStatus("请选择列表中的语言。", "error");
      languageSearch.focus();
      return false;
    }

    const file = card.querySelector("input[type='file']").files[0];
    if (file && file.size > maxFileBytes) {
      setStatus(`单个文件不能超过 ${humanSize(maxFileBytes)}。`, "error");
      card.querySelector("input[type='file']").focus();
      return false;
    }
  }
  if (!captchaToken.value || !captchaAnswer.value.trim()) {
    setStatus("请填写验证码。", "error");
    captchaAnswer.focus();
    return false;
  }
  return true;
}

async function loadCaptcha() {
  try {
    const response = await fetch("/api/captcha");
    const result = await response.json();
    captchaToken.value = result.token;
    captchaAnswer.value = "";
    refreshCaptchaButton.textContent = result.question;
  } catch {
    refreshCaptchaButton.textContent = "刷新验证码";
    setStatus("验证码加载失败，请刷新页面。", "error");
  }
}

async function upload(event) {
  event.preventDefault();
  if (!validateChoices()) return;

  const submit = form.querySelector("button[type='submit']");
  submit.disabled = true;
  setStatus("正在上传，请稍候...");

  try {
    const response = await fetch("/api/upload", {
      method: "POST",
      body: new FormData(form),
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.error || "上传失败。");
    }
    setStatus(`上传成功，共保存 ${result.files.length} 个协议文件。`, "success");
    form.reset();
    regionName.value = "";
    regionCode.value = "";
    protocolList.innerHTML = "";
    addProtocol();
    await loadCaptcha();
  } catch (error) {
    setStatus(error.message, "error");
    await loadCaptcha();
  } finally {
    submit.disabled = false;
  }
}

fillOptions(regionOptions, regions);
fillOptions(languageOptions, languages);
regionSearch.addEventListener("input", syncRegion);
regionSearch.addEventListener("change", syncRegion);
addProtocolButton.addEventListener("click", addProtocol);
refreshCaptchaButton.addEventListener("click", loadCaptcha);
form.addEventListener("submit", upload);
addProtocol();
loadCaptcha();
