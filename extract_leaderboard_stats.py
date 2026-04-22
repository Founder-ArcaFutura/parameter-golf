import os
import json
import re
import csv

def parse_readme():
    runs = []

    if not os.path.exists('README.md'):
        return []

    with open('README.md', 'r') as f:
        content = f.read()

    # Split into sections
    leaderboard_section = re.search(r'## Leaderboard(.*?)(?=#### Unlimited Compute|$)', content, re.DOTALL)
    unlimited_section = re.search(r'#### Unlimited Compute Leaderboard & Non-record Submissions(.*?)(?=#### Requests for PRs|$)', content, re.DOTALL)

    sections = [
        (leaderboard_section, '10min_16mb'),
        (unlimited_section, 'non_record_16mb')
    ]

    for section_match, track in sections:
        if not section_match:
            continue

        section_text = section_match.group(1)
        # Find table rows
        rows = re.findall(r'\| (.*?) \| (.*?) \| (.*?) \| (.*?) \| (.*?) \| (.*?) \|', section_text)

        pos = 1
        for row in rows:
            run_name = row[0].strip()
            if run_name == 'Run' or run_name.startswith('---'):
                continue

            score = row[1].strip()
            author = row[2].strip()
            info_link = row[5].strip()

            path_match = re.search(r'\(records/(.*?)/README\.md\)', info_link)
            if not path_match:
                # Try without records/ prefix just in case
                path_match = re.search(r'\((.*?)/README\.md\)', info_link)

            path = None
            if path_match:
                path = path_match.group(1)
                if not path.startswith('records/'):
                    path = 'records/' + path

            runs.append({
                'position': pos if track == '10min_16mb' else 'Non-record',
                'run_name': run_name,
                'score': score,
                'author': author,
                'path': path,
                'track': track
            })
            if track == '10min_16mb':
                pos += 1

    return runs

def extract_log_data(log_path):
    try:
        with open(log_path, 'r', errors='ignore') as f:
            content = f.read()
    except Exception:
        return None, 0, 0

    lines = content.split('\n')

    seed = None
    max_step = 0
    max_time_ms = 0

    seed_match = re.search(r'seed\s*[:=]\s*(\d+)', content, re.IGNORECASE)
    if seed_match:
        seed = seed_match.group(1)

    for line in lines:
        # Standard format
        st_match = re.search(r'step\s*:\s*(\d+).*?train_time\s*:\s*(\d+)ms', line)
        if st_match:
            step = int(st_match.group(1))
            time_ms = int(st_match.group(2))
            if step >= max_step:
                max_step = step
                max_time_ms = max(max_time_ms, time_ms)
            continue

        stm_match = re.search(r'step\s*:\s*(\d+).*?train_time\s*:\s*([\d\.]+)m', line)
        if stm_match:
            step = int(stm_match.group(1))
            time_ms = int(float(stm_match.group(2)) * 60 * 1000)
            if step >= max_step:
                max_step = step
                max_time_ms = max(max_time_ms, time_ms)
            continue

        alt_match = re.search(r'^(\d+)/\d+.*?train_time\s*:\s*([\d\.]+)m', line)
        if alt_match:
            step = int(alt_match.group(1))
            time_ms = int(float(alt_match.group(2)) * 60 * 1000)
            if step >= max_step:
                max_step = step
                max_time_ms = max(max_time_ms, time_ms)
            continue

        se_match = re.search(r'stopping_early:.*?train_time:\s*(\d+)ms.*?step:\s*(\d+)', line)
        if se_match:
            time_ms = int(se_match.group(1))
            step = int(se_match.group(2))
            if step >= max_step:
                max_step = step
                max_time_ms = max(max_time_ms, time_ms)
            continue

        # Another variant: 1/20000 train_loss: 9.0111 train_time: 200ms
        alt_match_ms = re.search(r'^(\d+)/\d+.*?train_time\s*:\s*(\d+)ms', line)
        if alt_match_ms:
            step = int(alt_match_ms.group(1))
            time_ms = int(alt_match_ms.group(2))
            if step >= max_step:
                max_step = step
                max_time_ms = max(max_time_ms, time_ms)
            continue

    return seed, max_step, max_time_ms / 1000.0 if max_time_ms else 0

def main():
    readme_runs = parse_readme()
    extracted_data = []

    path_to_readme = {}
    for run in readme_runs:
        if run['path']:
            # Normalize path
            norm_path = os.path.normpath(run['path'])
            path_to_readme[norm_path] = run

    all_run_dirs = []
    for root, dirs, files in os.walk('records'):
        # Check for any variant of submission.json
        if any(f.startswith('submission') and f.endswith('.json') for f in files):
            all_run_dirs.append(root)

    for run_dir in sorted(all_run_dirs):
        norm_run_dir = os.path.normpath(run_dir)
        readme_info = path_to_readme.get(norm_run_dir)

        # Find submission.json or variant
        sub_files = [f for f in os.listdir(run_dir) if f.startswith('submission') and f.endswith('.json')]
        sub_data = {}
        if sub_files:
            sub_json_path = os.path.join(run_dir, sorted(sub_files)[0])
            try:
                with open(sub_json_path, 'r') as f:
                    sub_data = json.load(f)
            except Exception:
                pass

        run_name = readme_info['run_name'] if readme_info else sub_data.get('name', os.path.basename(run_dir))
        author = readme_info['author'] if readme_info else sub_data.get('author', 'Unknown')
        score = readme_info['score'] if readme_info else sub_data.get('val_bpb', 'N/A')
        position = readme_info['position'] if readme_info else 'N/A'
        track = readme_info['track'] if readme_info else ('10min_16mb' if 'track_10min_16mb' in run_dir else 'non_record_16mb')

        # Find logs
        log_files = [f for f in os.listdir(run_dir) if f.endswith('.log') or f.endswith('.txt') and ('log' in f or 'train' in f)]

        for log_file in sorted(log_files):
            # Skip some files that are clearly not logs
            if log_file in ['README.md', 'requirements.txt', 'submission.json']:
                continue

            seed, steps, time = extract_log_data(os.path.join(run_dir, log_file))

            if seed is None:
                seed_match = re.search(r'seed(\d+)', log_file)
                if seed_match:
                    seed = seed_match.group(1)
                else:
                    seed = 'unknown'

            extracted_data.append({
                'Track': track,
                'Position': position,
                'Run Name': run_name,
                'Author': author,
                'Seed': seed,
                'Total Steps': steps,
                'Wallclock Time (s)': round(time, 3),
                'Score (bpb)': score
            })

    # Write to CSV
    keys = ['Track', 'Position', 'Run Name', 'Author', 'Seed', 'Total Steps', 'Wallclock Time (s)', 'Score (bpb)']
    with open('leaderboard_data.csv', 'w', newline='') as f:
        dict_writer = csv.DictWriter(f, fieldnames=keys)
        dict_writer.writeheader()
        dict_writer.writerows(extracted_data)

    lb_time = sum(d['Wallclock Time (s)'] for d in extracted_data if d['Track'] == '10min_16mb')
    print(f"Total wallclock time for leaderboard runs: {lb_time:.3f} seconds")

if __name__ == '__main__':
    main()
