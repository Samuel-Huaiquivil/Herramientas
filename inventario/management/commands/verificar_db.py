"""Evidencia de la Actividad 5: a qué base nos conectamos y si el tráfico va cifrado."""
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = (
        "Informa el servidor PostgreSQL al que se conecta Django y si la conexión "
        "usa TLS (cifrado en tránsito). El cifrado en reposo se verifica en la consola de RDS."
    )

    def titulo(self, texto):
        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_HEADING(texto))

    def fila(self, etiqueta, valor):
        self.stdout.write(f"  {etiqueta:<22}: {valor}")

    def handle(self, *args, **opciones):
        cfg = settings.DATABASES["default"]

        self.titulo("1. Configuración de Django")
        self.fila("HOST", cfg["HOST"])
        self.fila("PORT", cfg["PORT"])
        self.fila("NAME", cfg["NAME"])
        self.fila("USER", cfg["USER"])
        self.fila("contraseña", "definida" if cfg["PASSWORD"] else self.style.ERROR("VACÍA"))
        origen = getattr(settings, "DB_CREDENCIALES_DESDE", "(desconocido)")
        if "Secrets Manager" in origen:
            self.stdout.write(f"  {'origen credenciales':<22}: " + self.style.SUCCESS(origen))
        else:
            self.fila("origen credenciales", origen)
        self.fila("sslmode", cfg.get("OPTIONS", {}).get("sslmode", "(sin definir)"))
        self.fila("sslrootcert", cfg.get("OPTIONS", {}).get("sslrootcert", "(sin definir)"))

        es_rds = ".rds.amazonaws.com" in str(cfg["HOST"])
        local = str(cfg["HOST"]) in ("localhost", "127.0.0.1", "")

        with connection.cursor() as cur:
            self.titulo("2. Servidor al que quedamos conectados")
            cur.execute("SELECT version()")
            self.fila("version()", cur.fetchone()[0].split(",")[0])
            cur.execute(
                "SELECT inet_server_addr()::text, inet_server_port(), "
                "current_database(), current_user"
            )
            ip, puerto, base, usuario = cur.fetchone()
            self.fila("IP del servidor", ip or "(socket local)")
            self.fila("puerto", puerto)
            self.fila("base de datos", base)
            self.fila("usuario conectado", usuario)

            self.titulo("3. Cifrado en tránsito (TLS)")
            cur.execute("SELECT * FROM pg_stat_ssl WHERE pid = pg_backend_pid()")
            columnas = [c.name for c in cur.description]
            datos = dict(zip(columnas, cur.fetchone()))
            cifrada = bool(datos.get("ssl"))
            estilo = self.style.SUCCESS if cifrada else self.style.ERROR
            self.stdout.write(estilo(f"  conexión cifrada      : {cifrada}"))
            for clave in ("version", "cipher", "bits"):
                if datos.get(clave) is not None:
                    self.fila(clave, datos[clave])

        self.titulo("4. Lectura del resultado")
        if es_rds and cifrada:
            self.stdout.write(self.style.SUCCESS("  Base separada en RDS y tráfico cifrado con TLS."))
            if cfg.get("OPTIONS", {}).get("sslmode") != "verify-full":
                self.stdout.write(
                    self.style.WARNING(
                        "  Falta lo último: con sslmode distinto de verify-full el certificado\n"
                        "  no se valida, así que el canal va cifrado pero no autenticado."
                    )
                )
        elif es_rds and not cifrada:
            self.stdout.write(
                self.style.ERROR("  Estás en RDS pero SIN cifrar. Sube DB_SSLMODE a verify-full.")
            )
        elif local:
            self.stdout.write(
                "  Base local: esto es lo esperado en desarrollo. Para la evidencia de la\n"
                "  actividad hay que ejecutar este comando EN LA EC2 apuntando a RDS."
            )
        else:
            self.stdout.write(f"  Host no reconocido como RDS ni como local: {cfg['HOST']}")

        self.stdout.write("")
        self.stdout.write(
            "  El cifrado EN REPOSO no se puede consultar por SQL: se verifica en la\n"
            "  consola de RDS (pestaña Configuration -> Storage -> Encryption)."
        )
