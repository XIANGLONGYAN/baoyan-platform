"""Local model configuration with current-user Windows encrypted storage."""

import json
import os
import urllib.request
from urllib.parse import urlsplit


class ModelOutputError(ValueError):
    def __init__(self, message, response):
        super().__init__(message)
        self.usage = response.get("usage", {})
        self.finish_reason = response.get("choices", [{}])[0].get("finish_reason")


def prompt_config(action="确认配置并继续", *, base_url=None, model="", notice="", provider="OpenAI", force=False, credential_path=None):
    saved = None
    if os.name == "nt":
        from local_model_credentials import load_config
        try:
            saved = load_config(credential_path)
        except (OSError, ValueError):
            notice = "已保存的配置无法读取，请重新配置。"
        if saved and not force:
            return saved
    import tkinter as tk
    from tkinter import messagebox, ttk

    window = tk.Tk()
    window.title("小红书评论 · 本次模型配置")
    window.geometry("560x350")
    window.resizable(False, False)
    fields = {
        "provider": tk.StringVar(value=saved["provider"] if saved else provider),
        "base_url": tk.StringVar(value=saved["base_url"] if saved else base_url or (
            "https://api.openai.com/v1" if provider == "OpenAI" else "https://api.deepseek.com")),
        "model": tk.StringVar(value=saved["model"] if saved else model),
        "api_key": tk.StringVar(value=saved["api_key"] if saved else ""),
    }
    result = {}
    frame = ttk.Frame(window, padding=24)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(1, weight=1)
    for row, (key, label) in enumerate([
        ("provider", "服务商"), ("base_url", "API 地址"),
        ("model", "模型名称"), ("api_key", "本次 API Key"),
    ]):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=8)
        if key == "provider":
            widget = ttk.Combobox(frame, textvariable=fields[key],
                                  values=["OpenAI", "DeepSeek"], state="readonly")
            def change_provider(event):
                fields["base_url"].set(
                    "https://api.openai.com/v1" if fields["provider"].get() == "OpenAI"
                    else "https://api.deepseek.com")
                fields["model"].set("")
            widget.bind("<<ComboboxSelected>>", change_provider)
        else:
            widget = ttk.Entry(frame, textvariable=fields[key],
                               show="*" if key == "api_key" else "")
        widget.grid(row=row, column=1, sticky="ew", padx=(16, 0))
    ttk.Label(frame, text=(notice + "\n" if notice else "") +
              ("配置由 Windows 当前用户加密保存，后续任务自动读取。" if os.name == "nt"
               else "当前环境仅保留本次运行配置。"), wraplength=490).grid(
        row=4, column=0, columnspan=2, sticky="w", pady=16)

    def submit():
        values = {key: value.get().strip() for key, value in fields.items()}
        address = urlsplit(values["base_url"])
        if not all(values.values()) or address.scheme != "https" or not address.hostname:
            messagebox.showerror("配置未完成", "请填全配置，并使用 HTTPS API 地址。")
            return
        if address.username or address.password or address.query or address.fragment:
            messagebox.showerror("API 地址无效", "请填写 API 基础地址。")
            return
        if os.name == "nt":
            from local_model_credentials import save_config
            try:
                save_config(values, credential_path)
            except OSError:
                messagebox.showerror("保存失败", "本机加密配置保存失败，请检查本地目录权限。")
                return
        result.update(values)
        window.destroy()

    ttk.Button(frame, text=action, command=submit).grid(
        row=5, column=0, columnspan=2, pady=8)
    window.lift()
    window.attributes("-topmost", True)
    window.after(1200, lambda: window.attributes("-topmost", False))
    window.mainloop()
    if not result:
        raise SystemExit("配置已取消")
    return result


def configure_local():
    prompt_config("保存本机配置", provider="DeepSeek", model="deepseek-v4-pro", force=True)


def request_json(config, system, user, *, response_metadata=None):
    if config["provider"] == "OpenAI":
        endpoint = "/responses"
        payload = {
            "model": config["model"],
            "input": [{"role": "developer", "content": system},
                      {"role": "user", "content": user}],
            "text": {"format": {"type": "json_object"}},
            "max_output_tokens": config.get("max_output_tokens", 4500),
            "store": False,
            "reasoning": {"effort": "medium"},
        }
    else:
        endpoint = "/chat/completions"
        payload = {
            "model": config["model"], "max_tokens": config.get("max_output_tokens", 8192),
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
        }
        if config.get("reasoning_effort"):
            payload["reasoning_effort"] = config["reasoning_effort"]
    request = urllib.request.Request(
        config["base_url"].rstrip("/") + endpoint,
        data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + config["api_key"],
                 "Content-Type": "application/json",
                 "User-Agent": "mentor-comment-pilot/1.0"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        result = json.load(response)
    if response_metadata is not None:
        response_metadata.update({key: result.get(key) for key in ("id", "model", "status")})
    if config["provider"] == "OpenAI":
        if result.get("status") != "completed":
            raise ModelOutputError("MODEL_RESPONSE_INCOMPLETE", result)
        content = "".join(
            part.get("text", "") for item in result.get("output", [])
            for part in item.get("content", []) if part.get("type") == "output_text"
        )
    else:
        content = result["choices"][0]["message"]["content"]
        if result["choices"][0].get("finish_reason") == "length":
            raise ModelOutputError("MODEL_OUTPUT_TRUNCATED", result)
    try:
        return json.loads(content), result.get("usage", {})
    except (ValueError, TypeError):
        raise ModelOutputError("MODEL_OUTPUT_INVALID_JSON", result) from None


if __name__ == "__main__":
    configure_local()
