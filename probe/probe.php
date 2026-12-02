<?php

declare(strict_types=1);

/*
 * Measurements 1 and 2 of rak200/workflow's RFC 0001: which PDO drivers the pipeline's PHP has,
 * and what a connection and prepared round trips cost against each service the job started.
 *
 * Reads LAB_MARIADB_DSN and LAB_PGSQL_DSN; an engine without its DSN is not probed. Prints one
 * `LAB_RESULT {json}` line for scripts/collect.py and a table for the job summary. Exits 1 when a
 * configured engine cannot be used, so a missing driver turns the job red instead of passing.
 */

$result = [
    'php' => PHP_VERSION,
    'drivers' => PDO::getAvailableDrivers(),
    'engines' => [],
];

$targets = [
    'mariadb' => getenv('LAB_MARIADB_DSN') ?: null,
    'pgsql' => getenv('LAB_PGSQL_DSN') ?: null,
];
$failed = false;

foreach ($targets as $engine => $dsn) {
    if ($dsn === null) {
        continue;
    }
    $row = [];
    try {
        $t0 = hrtime(true);
        $pdo = new PDO(
            $dsn,
            getenv('LAB_USER') ?: '',
            getenv('LAB_PASSWORD') ?: '',
            [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION],
        );
        $row['connect_ms'] = round((hrtime(true) - $t0) / 1e6, 2);
        $row['server_version'] = $pdo->getAttribute(PDO::ATTR_SERVER_VERSION);
        $row['emulated'] = (bool) $pdo->getAttribute(PDO::ATTR_EMULATE_PREPARES);

        // Read round trips: one prepared statement, executed 200 times.
        $select = $pdo->prepare('SELECT ?');
        $times = [];
        for ($i = 0; $i < 200; $i++) {
            $t = hrtime(true);
            $select->execute([$i]);
            $select->fetchColumn();
            $times[] = (hrtime(true) - $t) / 1e3;
        }
        sort($times);
        $row['select_us_median'] = round($times[100], 1);
        $row['select_us_p95'] = round($times[190], 1);

        // Writes: a regular table, since the server lives for this job only. 500 rows in one
        // transaction, then 100 in autocommit, where each row is its own durable commit.
        $pdo->exec('CREATE TABLE lab_t (id INT PRIMARY KEY, v VARCHAR(40))');
        $insert = $pdo->prepare('INSERT INTO lab_t (id, v) VALUES (?, ?)');
        $t = hrtime(true);
        $pdo->beginTransaction();
        for ($i = 0; $i < 500; $i++) {
            $insert->execute([$i, "value $i"]);
        }
        $pdo->commit();
        $row['insert500_tx_ms'] = round((hrtime(true) - $t) / 1e6, 1);
        $t = hrtime(true);
        for ($i = 500; $i < 600; $i++) {
            $insert->execute([$i, "value $i"]);
        }
        $row['insert100_autocommit_ms'] = round((hrtime(true) - $t) / 1e6, 1);
        $row['rows'] = (int) $pdo->query('SELECT COUNT(*) FROM lab_t')->fetchColumn();
    } catch (Throwable $e) {
        $row['error'] = $e->getMessage();
        $failed = true;
    }
    $result['engines'][$engine] = $row;
}

echo 'LAB_RESULT ' . json_encode(['engines' => (object) $result['engines']] + $result, JSON_UNESCAPED_SLASHES) . PHP_EOL;

$summary = getenv('GITHUB_STEP_SUMMARY');
if ($summary !== false && $summary !== '') {
    $lines = ['| | value |', '| --- | --- |'];
    $lines[] = '| PHP | ' . $result['php'] . ' |';
    $lines[] = '| PDO drivers | ' . implode(', ', $result['drivers']) . ' |';
    foreach ($result['engines'] as $engine => $row) {
        foreach ($row as $key => $value) {
            $lines[] = "| $engine $key | " . (is_bool($value) ? var_export($value, true) : $value) . ' |';
        }
    }
    file_put_contents($summary, implode(PHP_EOL, $lines) . PHP_EOL, FILE_APPEND);
}

exit($failed ? 1 : 0);
