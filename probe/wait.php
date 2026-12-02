<?php

declare(strict_types=1);

/*
 * Waits in a step, instead of in the runner, for each engine whose DSN is set. Every 100 ms it
 * tries each engine that has not answered yet: connect over TCP and `SELECT 1`. Both entrypoints
 * initialise behind a server that does not listen on TCP, so an answer means the real server is up
 * with its database and user created.
 *
 * Prints `LAB_WAIT {json}` with the moment each engine answered, so scripts/collect.py can measure
 * readiness from the container's start in the job log. Gives up after 120 s and exits 1.
 */

$engines = [];
foreach (['mariadb' => 'LAB_MARIADB_DSN', 'pgsql' => 'LAB_PGSQL_DSN'] as $engine => $variable) {
    $dsn = getenv($variable);
    if ($dsn !== false && $dsn !== '') {
        $engines[$engine] = ['dsn' => $dsn, 'attempts' => 0, 'error' => null, 'ready_at' => null];
    }
}

$start = microtime(true);
$deadline = $start + 120;
while (array_filter($engines, static fn (array $e): bool => $e['ready_at'] === null) !== []) {
    foreach ($engines as $name => $engine) {
        if ($engine['ready_at'] !== null) {
            continue;
        }
        $engines[$name]['attempts']++;
        try {
            $pdo = new PDO($engine['dsn'], getenv('LAB_USER') ?: '', getenv('LAB_PASSWORD') ?: '', [
                PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
                PDO::ATTR_TIMEOUT => 1,
            ]);
            $pdo->query('SELECT 1')->fetchColumn();
            $engines[$name]['ready_at'] = microtime(true);
        } catch (PDOException $e) {
            $engines[$name]['error'] = $e->getMessage();
        }
    }
    if (microtime(true) > $deadline) {
        break;
    }
    usleep(100_000);
}

$stamp = static fn (float $t): string => gmdate('Y-m-d\TH:i:s', (int) $t) . sprintf('.%03dZ', (int) (($t - floor($t)) * 1000));
$out = [];
$failed = false;
foreach ($engines as $name => $engine) {
    $ready = $engine['ready_at'] !== null;
    $failed = $failed || !$ready;
    $out[$name] = [
        'ready' => $ready,
        'ready_at' => $ready ? $stamp($engine['ready_at']) : null,
        'waited_ms' => $ready ? (int) round(($engine['ready_at'] - $start) * 1000) : null,
        'attempts' => $engine['attempts'],
        'last_error' => $ready ? null : $engine['error'],
    ];
}

echo 'LAB_WAIT ' . json_encode((object) $out, JSON_UNESCAPED_SLASHES) . PHP_EOL;
exit($failed ? 1 : 0);
