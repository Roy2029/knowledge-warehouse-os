﻿@echo off
chcp 65001 >nul
title Research OS 启动器

echo ========================================
echo   Research OS —— 个人知识操作系统
echo ========================================
echo.

set ROOT=%~dp0
set BACKEND=%ROOT%app\backend
set FRONTEND=%ROOT%app\frontend

:: ---- 环境检查 ----
echo [1/5] 检查环境...

python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 Python，请先安装 Python 3.11+
    pause
    exit /b 1
)
echo   Python: 已就绪

node --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 Node.js，请先安装 Node.js 18+
    pause
    exit /b 1
)
echo   Node.js: 已就绪

:: ---- 安装后端依赖 ----
echo.
echo [2/5] 检查后端依赖...
cd /d "%BACKEND%"
python -c "import research_os" >nul 2>&1
if errorlevel 1 (
    echo   正在安装后端依赖...
    pip install -e ".[dev]" -q
    if errorlevel 1 (
        echo [错误] 后端依赖安装失败
        pause
        exit /b 1
    )
)
echo   后端依赖: 已就绪

:: ---- 初始化数据库 ----
echo.
echo [3/5] 初始化数据库...
cd /d "%BACKEND%"
python -m research_os.cli initdb
if errorlevel 1 (
    echo [警告] 数据库初始化失败，可能已存在
)
echo   数据库: 已就绪

:: ---- 检查前端依赖 ----
echo.
echo [4/5] 检查前端依赖...
cd /d "%FRONTEND%"
if not exist "node_modules" (
    echo   正在安装前端依赖...
    call npm install
    if errorlevel 1 (
        echo [错误] npm install 失败
        pause
        exit /b 1
    )
)
echo   前端依赖: 已就绪

:: ---- 启动服务 ----
echo.
echo [5/5] 启动服务...
echo.
echo   - API 服务器    http://127.0.0.1:8000
echo   - 前端开发服务器  http://localhost:5173
echo   - Pipeline Worker
echo.

:: 启动 API 服务器（新窗口）
start "Research OS - API" /D "%BACKEND%" "%COMSPEC%" /K "title Research OS - API && python -m uvicorn research_os.main:app --host 127.0.0.1 --port 8000 --reload"
echo   [OK] API 服务器 (端口 8000)

:: 等 API 先起来
timeout /t 2 /nobreak >nul

:: 启动 Worker
start "Research OS - Worker" /D "%BACKEND%" "%COMSPEC%" /K "title Research OS - Worker && python -m research_os.cli worker --id 1"
echo   [OK] Pipeline Worker

:: 启动前端
start "Research OS - Frontend" /D "%FRONTEND%" "%COMSPEC%" /K "title Research OS - Frontend && npm run dev"
echo   [OK] 前端开发服务器 (端口 5173)

:: 打开浏览器
echo.
echo   等待前端就绪...
timeout /t 5 /nobreak >nul
start http://localhost:5173

echo.
echo ========================================
echo   Research OS 已启动！
echo.
echo   前端   http://localhost:5173
echo   API    http://127.0.0.1:8000
echo   Docs   http://127.0.0.1:8000/docs
echo.
echo   关闭本窗口不会停止服务。
echo   各服务窗口按 Ctrl+C 停止。
echo ========================================
echo.

pause
