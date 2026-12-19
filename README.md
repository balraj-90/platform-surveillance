# Platform Surveillance System

A lightweight Python tool that monitors a machine's running processes on a schedule. Every cycle it writes a detailed process log and emails you a health report with the log attached.

Works on Windows, Linux and macOS.

## Features

- **Periodic scans** of all running processes at an interval you choose
- **System snapshot** of CPU and RAM usage, classified as `NORMAL`, `MODERATE LOAD` or `HIGH LOAD`
- **Per-process data**: PID, name, CPU %, memory (MB), thread count and (optionally) open-file count
- **Normalised CPU values**: per-process CPU is divided by the logical core count, so it always stays within 0-100%
- **Email report** over Gmail SMTP (SSL) with a plain-text and an HTML version, and the full log attached
- **Automatic warnings** for high memory use, a single heavy process, or too many high-CPU processes
- **Log rotation**: only the newest 10 process logs are kept, and the internal `system.log` rotates at 1 MB
- **Fault tolerant**: a failed run (for example, no network) is logged and the scheduler keeps going

## How it works

Each cycle runs these steps in order:

1. **Snapshot**: measure system-wide CPU and RAM once, so every output uses the same numbers.
2. **Scan**: sample all processes twice, 0.2 s apart, to compute CPU usage.
3. **Log**: write `Platform_<timestamp>.log` (all processes, sorted by memory) and delete old logs.
4. **Summarise**: compute totals, top-5 CPU and memory lists, and the CPU distribution.
5. **Email**: send the report with the log file attached.

The first cycle runs immediately when you start the program, and then repeats every `<interval>` minutes until you press `Ctrl+C`.

## Requirements

- Python 3.8 or newer
- A Gmail account with 2-Step Verification enabled (needed to create an App Password)
- Python packages: `psutil`, `schedule`, `python-dotenv` (listed in `requirements.txt`)

## Installation

```bash
git clone https://github.com/<your-username>/platform-surveillance.git
cd platform-surveillance

# optional but recommended: use a virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install -r requirements.txt
```

## Configuration

### 1. Create a Gmail App Password

1. Go to your Google Account, then **Security**.
2. Turn on **2-Step Verification** if it isn't already on.
3. Open **App passwords**, create one (for example, named "Platform Surveillance") and copy the 16-character password.

### 2. Create your `.env` file

```bash
cp .env.example .env        # Windows: copy .env.example .env
```

Then edit `.env`:

```
EMAIL=your_sender@gmail.com
APP_PASSWORD=your_16_char_app_password
```

`EMAIL` is the account that sends the report. The recipient is given on the command line. **Never commit `.env`**; it is already listed in `.gitignore`.

## Usage

```bash
python platform_surveillance.py <log_folder> <receiver_email> <interval_minutes> [--open-files]
```

| Argument | Description |
|---|---|
| `log_folder` | Folder where process logs are stored (created if missing) |
| `receiver_email` | Address that receives the report |
| `interval_minutes` | Minutes between reports (must be a positive integer) |
| `--open-files` | Also count open files per process (slow, especially on Windows) |

### Examples

```bash
# Report every 30 minutes, logs saved in ./logs
python platform_surveillance.py logs me@example.com 30

# Report every 10 minutes, including open-file counts
python platform_surveillance.py logs me@example.com 10 --open-files
```

Press `Ctrl+C` to stop.

## Sample email report

```
============================================================
SYSTEM MONITORING REPORT
============================================================

Report Generated At : 2026-12-19 16:30:00

SYSTEM HEALTH
------------------------------------------------------------
OS        : Windows 11
Machine   : AMD64
Processor : Intel64 Family 6 Model 140
CPU Usage    :  23.50 %
RAM Usage    :  64.20 %
Status       : MODERATE LOAD

PROCESS SUMMARY
------------------------------------------------------------
Total Processes : 214

Process Distribution:
  High CPU (>10%)     : 1
  Medium CPU (5-10%)  : 3
  Low CPU (<=5%)     : 209

TOP 5 CPU PROCESSES
...
TOP 5 MEMORY PROCESSES
...
WARNINGS
------------------------------------------------------------
! High Memory Usage Detected (>60%)
```

The email subject looks like `System Report - MODERATE LOAD - 16:30:00`.

## Thresholds and settings

All tunable values are constants at the top of `platform_surveillance.py`:

| Constant | Default | Meaning |
|---|---|---|
| `LOAD_HIGH` | 80 | CPU or RAM above this % gives status `HIGH LOAD` |
| `LOAD_MODERATE` | 60 | CPU or RAM above this % gives status `MODERATE LOAD` and a memory warning |
| `CPU_HIGH` / `CPU_MEDIUM` | 10 / 5 | Per-process CPU buckets (% of total machine CPU) |
| `CPU_PROCESS_WARN` | 30 | Warn if a single process exceeds this CPU % |
| `HIGH_CPU_RATIO_WARN` | 0.10 | Warn if more than 10% of processes are in the "high" bucket |
| `MAX_LOG_FILES` | 10 | Number of process logs kept in the log folder |
| `CPU_SAMPLE_DELAY` | 0.2 | Seconds between the two CPU sampling passes |
| `SMTP_HOST` / `SMTP_PORT` | smtp.gmail.com / 465 | Mail server (SSL) |

## Output files

| File | Location | Purpose |
|---|---|---|
| `Platform_YYYY-MM-DD_HH-MM-SS.log` | `<log_folder>/` | Full process list for one scan; also emailed |
| `system.log` | Folder you run the script from | The program's own activity and error log |

## Running in the background

**Linux / macOS**

```bash
nohup python platform_surveillance.py logs me@example.com 30 > /dev/null 2>&1 &
```

**Windows**: use Task Scheduler to start `python platform_surveillance.py ...` at logon, or run it with `pythonw` to avoid a console window.

## Troubleshooting

| Problem | Likely cause and fix |
|---|---|
| `Email credentials not found in .env` (in `system.log`) | `.env` is missing, in the wrong folder, or `EMAIL` / `APP_PASSWORD` is empty |
| `Email sending failed: ... Authentication` | Use a Gmail **App Password**, not your normal password |
| Email fails with a timeout | Check your internet connection and that port 465 isn't blocked by a firewall |
| Open Files shows `N/A` for many processes | Normal for system processes; run with higher privileges if you need more |
| `--open-files` makes each cycle slow | Expected on Windows; omit the flag for faster scans |

For anything else, check `system.log` first.

## Privacy and security

- The report and log list the **names of every process** on the machine. Only send them to addresses you trust.
- Keep `.env` private. If your App Password is ever exposed (for example, committed by mistake), revoke it in your Google Account and create a new one.

## Project structure

```
platform-surveillance/
├── platform_surveillance.py   # the application
├── requirements.txt           # Python dependencies
├── .env.example               # template for credentials
├── .gitignore                 # keeps .env and logs out of git
├── LICENSE                    # MIT license
└── README.md
```

## License

Released under the MIT License. See [LICENSE](LICENSE).

## Author

Balraj Jagtap
