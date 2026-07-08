module.exports = {
  apps: [
    {
      name: "bizindex",
      cwd: `${__dirname}/backend`,
      script: "venv/bin/python",
      args: "-m uvicorn main:root_app --host 127.0.0.1 --port 3012",
      env: { PORT: "3012" },
    },
  ],
}
