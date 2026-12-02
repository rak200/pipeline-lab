<?php

declare(strict_types=1);

namespace Rak200\SqlBuilder\Tests\Integration;

use PDO;
use PHPUnit\Framework\Attributes\CoversNothing;
use PHPUnit\Framework\Attributes\DataProvider;
use PHPUnit\Framework\Attributes\Group;
use PHPUnit\Framework\TestCase;
use Rak200\SqlBuilder\Common\Enum\Operator\Binary;
use Rak200\SqlBuilder\Common\Expr;
use Rak200\SqlBuilder\Dialect\Dialect;
use Rak200\SqlBuilder\Dml\Select;

/**
 * Copied into a rak200/sql-builder checkout by rak200/pipeline-lab's e3, to give a database job a
 * suite to run: prepared round trips through sql-builder against the job's MariaDB and PostgreSQL.
 *
 * It times the job and does not grade the library. The PostgreSQL cases bind through named
 * placeholders, because 0.14.1's `$N` binds NULL (rak200/sql-builder#28).
 */
#[CoversNothing]
#[Group('database')]
final class LabDatabaseRoundTripTest extends TestCase
{
    /** @var array<string, PDO> */
    private static array $connections = [];

    /** @return iterable<string, array{string, int}> */
    public static function cases(): iterable
    {
        foreach (['mariadb', 'pgsql'] as $engine) {
            for ($id = 1; $id <= 20; $id++) {
                yield "$engine #$id" => [$engine, $id];
            }
        }
    }

    #[DataProvider('cases')]
    public function testPreparedSelectFindsTheRow(string $engine, int $id): void
    {
        $value = $engine === 'pgsql' ? Expr::param('id', $id) : Expr::val($id);
        $prepared = Select::create()->select('id', 'v')->from('lab_rt')
            ->where(Expr::binary('id', Binary::Eq, $value))
            ->prepare(self::dialect($engine));

        $statement = self::connection($engine)->prepare($prepared->sql);
        $statement->execute($prepared->parameters);

        self::assertSame("value $id", $statement->fetch(PDO::FETCH_ASSOC)['v'] ?? null);
    }

    private static function connection(string $engine): PDO
    {
        if (isset(self::$connections[$engine])) {
            return self::$connections[$engine];
        }
        $dsn = getenv($engine === 'mariadb' ? 'LAB_MARIADB_DSN' : 'LAB_PGSQL_DSN');
        if ($dsn === false || $dsn === '') {
            self::markTestSkipped("no DSN for $engine");
        }
        $pdo = new PDO($dsn, getenv('LAB_USER') ?: '', getenv('LAB_PASSWORD') ?: '', [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
        ]);
        $pdo->exec('DROP TABLE IF EXISTS lab_rt');
        $pdo->exec('CREATE TABLE lab_rt (id INT PRIMARY KEY, v VARCHAR(40))');
        $insert = $pdo->prepare('INSERT INTO lab_rt (id, v) VALUES (?, ?)');
        for ($i = 1; $i <= 20; $i++) {
            $insert->execute([$i, "value $i"]);
        }

        return self::$connections[$engine] = $pdo;
    }

    private static function dialect(string $engine): Dialect
    {
        return Dialect::fromDsn($engine === 'mariadb' ? 'mysql://?version=11.8' : 'pgsql://?version=17');
    }
}
