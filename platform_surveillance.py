"""
Platform Surveillance System
Author : Balraj Jagtap

Periodically scans running processes, writes a log file, and emails a
summary report.

Usage:
    python platform_surveillance.py <log_folder> <receiver_email> <interval_minutes>
    python platform_surveillance.py logs me@example.com 30 --open-files

Environment (.env):
    EMAIL=<sender gmail address>
    APP_PASSWORD=<gmail app password>
"""

import argparse
import html
import logging
import os
import platform
import smtplib
import sys
import time
from email.message import EmailMessage
from logging.handlers import RotatingFileHandler

import psutil
import schedule
from dotenv import load_dotenv

load_dotenv()

# ---------------- CONSTANTS ----------------
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
SMTP_TIMEOUT = 30            # seconds

MAX_LOG_FILES = 10           # process logs kept in the log folder
CPU_SAMPLE_DELAY = 0.2       # seconds between the two CPU sampling passes

# System load thresholds (percent), used for both status and warnings
LOAD_HIGH = 80
LOAD_MODERATE = 60

# Per-process CPU buckets (percent of total machine CPU)
CPU_HIGH = 10
CPU_MEDIUM = 5
CPU_PROCESS_WARN = 30        # single-process warning threshold
HIGH_CPU_RATIO_WARN = 0.10   # warn if >10% of processes are "high"

IGNORED_PROCESSES = {"system idle process"}

# ---------------- LOGGING CONFIG ----------------
handler = RotatingFileHandler(
    "system.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
)
handler.setFormatter(
    logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
)
logging.basicConfig(level=logging.INFO, handlers=[handler])

BORDER = "-" * 60
DOUBLE_BORDER = "=" * 60


# ======================================================================
# SYSTEM SNAPSHOT
# ======================================================================

# --------------------------------------------------------------------------
# Function    : take_system_snapshot
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : Measures system-wide CPU and RAM usage once and classifies
#               the load status (NORMAL / MODERATE LOAD / HIGH LOAD), so
#               every output uses the same numbers.
# Input       :
#   - None
# Output      :
#   - dict : {'cpu': float, 'ram': float, 'status': str}
# --------------------------------------------------------------------------
def take_system_snapshot():
    """Measure system-wide CPU/RAM once so every output agrees."""
    cpu = psutil.cpu_percent(interval=0.5)
    ram = psutil.virtual_memory().percent

    if cpu > LOAD_HIGH or ram > LOAD_HIGH:
        status = "HIGH LOAD"
    elif cpu > LOAD_MODERATE or ram > LOAD_MODERATE:
        status = "MODERATE LOAD"
    else:
        status = "NORMAL"

    return {"cpu": cpu, "ram": ram, "status": status}


# ======================================================================
# PROCESS SCAN
# ======================================================================

# --------------------------------------------------------------------------
# Function    : process_scan
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : Scans all running processes and collects PID, name, CPU %,
#               memory and thread count. CPU is sampled over a short delay
#               and normalised by the logical core count so it stays within
#               0-100.
# Input       :
#   - include_open_files (bool) : count open files per process (slow).
#     Default False
# Output      :
#   - list[dict] : one dict per readable process with keys pid, name,
#     cpu_percent, memory_mb, num_threads, open_files_count (None if
#     unavailable)
# --------------------------------------------------------------------------
def process_scan(include_open_files=False):
    """
    Return a list of dicts describing every readable process.

    CPU is measured over CPU_SAMPLE_DELAY seconds and normalised by the
    logical core count, so values stay within 0-100 (psutil otherwise
    reports per-core totals that can exceed 100 on multi-core machines).
    """
    cores = psutil.cpu_count() or 1
    procs = []

    # Pass 1: prime the CPU counters on the SAME Process objects
    for proc in psutil.process_iter():
        try:
            proc.cpu_percent(None)
            procs.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

    time.sleep(CPU_SAMPLE_DELAY)

    # Pass 2: read the values
    process_list = []
    attrs = ["pid", "name", "cpu_percent", "memory_info", "num_threads"]

    for proc in procs:
        try:
            data = proc.as_dict(attrs=attrs, ad_value=None)
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            continue

        mem_info = data.get("memory_info")
        info = {
            "pid": data["pid"],
            "name": data.get("name") or "?",
            "cpu_percent": (data.get("cpu_percent") or 0.0) / cores,
            "memory_mb": (mem_info.rss / (1024 * 1024)) if mem_info else 0.0,
            "num_threads": data.get("num_threads") or 0,
            "open_files_count": None,
        }

        if include_open_files:
            try:
                info["open_files_count"] = len(proc.open_files())
            except (psutil.Error, OSError):
                pass  # stays None

        process_list.append(info)

    return process_list


# ======================================================================
# LOG FILE (ALL PROCESSES)
# ======================================================================

# --------------------------------------------------------------------------
# Function    : create_log
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : Writes a detailed log file of all processes (sorted by
#               memory, highest first) and then rotates old logs.
# Input       :
#   - folder_name (str) : folder in which the log is stored (created if
#     missing)
#   - process_data (list[dict]) : output of process_scan()
#   - snapshot (dict) : output of take_system_snapshot()
# Output      :
#   - str : path of the log file that was created
# --------------------------------------------------------------------------
def create_log(folder_name, process_data, snapshot):
    os.makedirs(folder_name, exist_ok=True)

    timestamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    file_name = os.path.join(folder_name, f"Platform_{timestamp}.log")

    process_data = sorted(process_data, key=lambda p: p["memory_mb"], reverse=True)

    with open(file_name, "w", encoding="utf-8") as f:
        f.write(BORDER + "\n")
        f.write("Platform Surveillance System\n")
        f.write("Log Created At : " + time.ctime() + "\n")
        f.write(BORDER + "\n\n")

        f.write("SYSTEM INFORMATION\n")
        f.write(BORDER + "\n")
        f.write(f"CPU Usage : {snapshot['cpu']} %\n")
        f.write(f"RAM Usage : {snapshot['ram']} %\n")
        f.write(BORDER + "\n\n")

        f.write("ALL RUNNING PROCESSES\n")
        f.write(BORDER + "\n")

        for info in process_data:
            open_files = info["open_files_count"]
            f.write(f"PID : {info['pid']}\n")
            f.write(f"Name : {info['name']}\n")
            f.write(f"CPU % : {info['cpu_percent']:.2f}\n")
            f.write(f"Memory (MB) : {info['memory_mb']:.2f}\n")
            f.write(f"Threads : {info['num_threads']}\n")
            f.write(f"Open Files : {'N/A' if open_files is None else open_files}\n")
            f.write(BORDER + "\n")

        f.write("END OF LOG\n")
        f.write(BORDER + "\n")

    logging.info("Log file created: %s", file_name)
    rotate_logs(folder_name)
    return file_name


# --------------------------------------------------------------------------
# Function    : rotate_logs
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : Deletes the oldest Platform_*.log files so only the newest
#               MAX_LOG_FILES remain.
# Input       :
#   - folder_name (str) : folder containing the log files
# Output      :
#   - None
# --------------------------------------------------------------------------
def rotate_logs(folder_name):
    """Keep only the newest MAX_LOG_FILES process logs."""
    files = [
        os.path.join(folder_name, name)
        for name in os.listdir(folder_name)
        if name.startswith("Platform_") and name.endswith(".log")
    ]
    files.sort(key=os.path.getmtime)

    for old in files[:-MAX_LOG_FILES]:
        try:
            os.remove(old)
        except OSError as e:
            logging.warning("Could not delete old log %s: %s", old, e)


# ======================================================================
# SUMMARY
# ======================================================================

# --------------------------------------------------------------------------
# Function    : generate_summary
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : Builds summary statistics: total processes, top CPU / memory
#               process, top 5 lists and CPU distribution. The idle pseudo-
#               process is excluded from CPU statistics.
# Input       :
#   - process_data (list[dict]) : output of process_scan()
# Output      :
#   - dict : summary data, or None if process_data is empty
# --------------------------------------------------------------------------
def generate_summary(process_data):
    """Return a summary dict, or None if there is nothing to summarise."""
    if not process_data:
        return None

    # Exclude the idle pseudo-process from every CPU statistic
    filtered = [
        p for p in process_data if p["name"].lower() not in IGNORED_PROCESSES
    ] or process_data

    by_cpu = sorted(filtered, key=lambda p: p["cpu_percent"], reverse=True)
    by_mem = sorted(process_data, key=lambda p: p["memory_mb"], reverse=True)

    return {
        "total_process": len(process_data),
        "top_cpu": by_cpu[0],
        "top_memory": by_mem[0],
        "top5_cpu": by_cpu[:5],
        "top5_memory": by_mem[:5],
        "cpu_distribution": {
            "high": sum(1 for p in filtered if p["cpu_percent"] > CPU_HIGH),
            "medium": sum(
                1 for p in filtered if CPU_MEDIUM < p["cpu_percent"] <= CPU_HIGH
            ),
            "low": sum(1 for p in filtered if p["cpu_percent"] <= CPU_MEDIUM),
        },
        "filtered_count": len(filtered),
    }


# ======================================================================
# EMAIL
# ======================================================================

# --------------------------------------------------------------------------
# Function    : build_warnings
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : Creates the warning text for the report based on memory
#               usage, the busiest process and the number of high-CPU
#               processes.
# Input       :
#   - summary (dict) : output of generate_summary()
#   - snapshot (dict) : output of take_system_snapshot()
# Output      :
#   - str : warning lines, or 'No major issues detected'
# --------------------------------------------------------------------------
def build_warnings(summary, snapshot):
    warnings = []

    if snapshot["ram"] > LOAD_MODERATE:
        warnings.append(f"High Memory Usage Detected (>{LOAD_MODERATE}%)")

    top = summary["top_cpu"]
    if top["cpu_percent"] > CPU_PROCESS_WARN:
        warnings.append(f"High CPU Process: {top['name']} ({top['cpu_percent']:.2f}%)")

    if summary["cpu_distribution"]["high"] > summary["filtered_count"] * HIGH_CPU_RATIO_WARN:
        warnings.append("Too many high CPU processes running")

    if not warnings:
        return "No major issues detected"
    return "\n".join(f"! {w}" for w in warnings)


# --------------------------------------------------------------------------
# Function    : build_report_body
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : Formats the full plain-text monitoring report used in the
#               email.
# Input       :
#   - summary (dict) : output of generate_summary()
#   - snapshot (dict) : output of take_system_snapshot()
# Output      :
#   - str : the formatted report
# --------------------------------------------------------------------------
def build_report_body(summary, snapshot):
    system_info = (
        f"OS        : {platform.system()} {platform.release()}\n"
        f"Machine   : {platform.machine()}\n"
        f"Processor : {platform.processor()}"
    )

    cpu_table = "".join(
        f"{p['name'][:22]:<22} {p['pid']:<8} {p['cpu_percent']:<10.2f} {p['memory_mb']:<12.2f}\n"
        for p in summary["top5_cpu"]
    )
    mem_table = "".join(
        f"{p['name'][:22]:<22} {p['pid']:<8} {p['memory_mb']:<12.2f}\n"
        for p in summary["top5_memory"]
    )

    dist = summary["cpu_distribution"]

    return f"""{DOUBLE_BORDER}
SYSTEM MONITORING REPORT
{DOUBLE_BORDER}

Report Generated At : {time.strftime("%Y-%m-%d %H:%M:%S")}

SYSTEM HEALTH
{BORDER}
{system_info}
CPU Usage    : {snapshot['cpu']:>6.2f} %
RAM Usage    : {snapshot['ram']:>6.2f} %
Status       : {snapshot['status']}

PROCESS SUMMARY
{BORDER}
Total Processes : {summary['total_process']}

Process Distribution:
  High CPU (>{CPU_HIGH}%)     : {dist['high']}
  Medium CPU ({CPU_MEDIUM}-{CPU_HIGH}%)  : {dist['medium']}
  Low CPU (<={CPU_MEDIUM}%)     : {dist['low']}

TOP 5 CPU PROCESSES
{BORDER}
{"Name":<22} {"PID":<8} {"CPU(%)":<10} {"Memory(MB)":<12}
{BORDER}
{cpu_table}
TOP 5 MEMORY PROCESSES
{BORDER}
{"Name":<22} {"PID":<8} {"Memory(MB)":<12}
{BORDER}
{mem_table}
WARNINGS
{BORDER}
{build_warnings(summary, snapshot)}

{DOUBLE_BORDER}
"""


# --------------------------------------------------------------------------
# Function    : send_email
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : Sends the report by Gmail SMTP (SSL) with the log file
#               attached. Credentials are read from the EMAIL and
#               APP_PASSWORD variables in .env. Failures are logged, not
#               raised.
# Input       :
#   - log_file_path (str) : log file to attach
#   - summary (dict) : output of generate_summary()
#   - snapshot (dict) : output of take_system_snapshot()
#   - receiver_email (str) : recipient address
# Output      :
#   - None
# --------------------------------------------------------------------------
def send_email(log_file_path, summary, snapshot, receiver_email):
    sender_email = os.getenv("EMAIL")
    app_password = os.getenv("APP_PASSWORD")

    if not sender_email or not app_password:
        logging.error("Email credentials not found in .env")
        return

    body = build_report_body(summary, snapshot)

    msg = EmailMessage()
    msg["Subject"] = f"System Report - {snapshot['status']} - {time.strftime('%H:%M:%S')}"
    msg["From"] = sender_email
    msg["To"] = receiver_email

    # Real plain-text fallback, HTML-escaped <pre> version for rich clients
    msg.set_content(body)
    msg.add_alternative(
        f"""<html>
<body>
<pre style="font-family: Consolas, monospace; font-size:14px; line-height:1.5;">
{html.escape(body)}
</pre>
</body>
</html>""",
        subtype="html",
    )

    try:
        with open(log_file_path, "rb") as f:
            msg.add_attachment(
                f.read(),
                maintype="application",
                subtype="octet-stream",
                filename=os.path.basename(log_file_path),
            )

        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT) as smtp:
            smtp.login(sender_email, app_password)
            smtp.send_message(msg)

        logging.info("Email sent successfully")

    except Exception as e:
        logging.error("Email sending failed: %s", e)
        print("Email failed to send - check system.log for details")


# ======================================================================
# JOB
# ======================================================================

# --------------------------------------------------------------------------
# Function    : job
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : One full monitoring cycle: snapshot, process scan, log
#               creation, summary and email. Skips the run if the scan
#               returns no data.
# Input       :
#   - folder (str) : log folder
#   - receiver_email (str) : recipient address
#   - include_open_files (bool) : count open files per process. Default
#     False
# Output      :
#   - None
# --------------------------------------------------------------------------
def job(folder, receiver_email, include_open_files=False):
    logging.info("Job started")

    snapshot = take_system_snapshot()
    process_data = process_scan(include_open_files)

    if not process_data:
        logging.warning("Process scan returned no data; skipping this run")
        return

    log_path = create_log(folder, process_data, snapshot)
    summary = generate_summary(process_data)
    send_email(log_path, summary, snapshot, receiver_email)


# --------------------------------------------------------------------------
# Function    : safe_job
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : Runs job() and logs any exception, so a single failed run
#               never stops the scheduler.
# Input       :
#   - *args, **kwargs : passed straight to job()
# Output      :
#   - None
# --------------------------------------------------------------------------
def safe_job(*args, **kwargs):
    """Run the job, but never let an exception stop the scheduler."""
    try:
        job(*args, **kwargs)
    except Exception:
        logging.exception("Job failed")
        print("Job failed - check system.log for details")


# ======================================================================
# MAIN
# ======================================================================

# --------------------------------------------------------------------------
# Function    : positive_int
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : argparse type-checker that accepts only integers greater
#               than 0.
# Input       :
#   - value (str) : raw command-line value
# Output      :
#   - int : the validated number (raises ArgumentTypeError otherwise)
# --------------------------------------------------------------------------
def positive_int(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


# --------------------------------------------------------------------------
# Function    : parse_args
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : Defines and parses the command-line arguments.
# Input       :
#   - None (reads sys.argv)
# Output      :
#   - argparse.Namespace : log_folder, receiver_email, interval, open_files
# --------------------------------------------------------------------------
def parse_args():
    parser = argparse.ArgumentParser(
        description="Platform Surveillance System: periodic process logs and email reports."
    )
    parser.add_argument("log_folder", help="folder where process logs are stored")
    parser.add_argument("receiver_email", help="address that receives the report")
    parser.add_argument(
        "interval", type=positive_int, help="minutes between reports"
    )
    parser.add_argument(
        "--open-files",
        action="store_true",
        help="also count open files per process (slow, especially on Windows)",
    )
    return parser.parse_args()


# --------------------------------------------------------------------------
# Function    : main
# Author      : Balraj Jagtap
# Date        : 19-12-2026
# Description : Program entry point: runs one job immediately, then
#               schedules it every <interval> minutes until stopped with
#               Ctrl+C.
# Input       :
#   - None (uses command-line arguments)
# Output      :
#   - None
# --------------------------------------------------------------------------
def main():
    args = parse_args()

    logging.info("System started")

    # Run once immediately instead of waiting a full interval
    safe_job(args.log_folder, args.receiver_email, args.open_files)

    schedule.every(args.interval).minutes.do(
        safe_job, args.log_folder, args.receiver_email, args.open_files
    )

    try:
        while True:
            schedule.run_pending()
            time.sleep(1)
    except KeyboardInterrupt:
        logging.info("System stopped by user")
        print("Stopped.")


if __name__ == "__main__":
    sys.exit(main())
