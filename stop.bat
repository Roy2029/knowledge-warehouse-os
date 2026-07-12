﻿@echo off
chcp 65001 >nul
title 停止 Research OS
echo ========================================
echo   停止 Research OS
echo ========================================
echo.

set STOPPED=0

:: 停止 API 服务器（监听端口 8000）
echo [1/3] 停止 API 服务器...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000.*LISTENING" 2^>nul') do (
    echo   发现进程 PID: %%a
    taskkill /PID %%a /F /T >nul 2>&1
    if errorlevel 1 (echo   [提示] 无法停止 PID %%a) else (echo   [完成] 已停止 API 服务器 ^(PID %%a^) & set STOPPED=1)
)
if %STOPPED%==0 echo   未发现运行中的 API 服务器
set STOPPED=0

:: 停止 Worker
echo.
echo [2/3] 停止 Pipeline Worker...
taskkill /FI "WINDOWTITLE eq Research OS - Worker*" /F /T >nul 2>&1
if errorlevel 1 (echo   未发现运行中的 Worker) else (echo   [完成] 已停止 Worker & set STOPPED=1)

:: 停止前端（监听端口 5173）
echo.
echo [3/3] 停止前端开发服务器...
set STOPPED=0
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173.*LISTENING" 2^>nul') do (
    echo   发现进程 PID: %%a
    taskkill /PID %%a /F /T >nul 2>&1
    if errorlevel 1 (echo   [提示] 无法停止 PID %%a) else (echo   [完成] 已停止前端 ^(PID %%a^) & set STOPPED=1)
)
if %STOPPED%==0 echo   未发现运行中的前端服务

:: 最后用窗口标题兜底清理
echo.
echo   清理残留窗口...
taskkill /FI "WINDOWTITLE eq Research OS*" /F /T >nul 2>&1

echo.
echo ========================================
echo   Research OS 所有服务已停止
echo ========================================
echo.
pause
