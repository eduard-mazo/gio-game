"""usuarios del servicio y acometidas

Anade el cuarto puesto de la partida —el usuario que esta al otro lado del
contador— y lo unico suyo que necesita sobrevivir a una reconexion: que tipo
de acometida ocupa.

El NIU del medidor NO se guarda a proposito. Es estado de una partida en
marcha, como el libro de alarmas o la configuracion del enlace: nace al
empezar y muere al terminar. Persistirlo obligaria a decidir que significa
un medidor de una partida que ya no existe, y no significa nada.

Revision ID: 7c1e0a4b93d2
Revises: 49093ae589c5
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '7c1e0a4b93d2'
down_revision: Union[str, None] = '49093ae589c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # `ALTER TYPE ... ADD VALUE` no puede convivir en la misma transaccion
    # con un uso del valor nuevo. Se saca de la transaccion de la migracion
    # para que el resto del bloque pueda referirse a el sin explotar.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE role ADD VALUE IF NOT EXISTS 'consumer'")

    premises = sa.Enum(
        'vivienda', 'conjunto', 'comercio', 'industria', name='premises'
    )
    premises.create(op.get_bind(), checkfirst=True)
    op.add_column('session_slots', sa.Column('premises', premises, nullable=True))


def downgrade() -> None:
    op.drop_column('session_slots', 'premises')
    sa.Enum(name='premises').drop(op.get_bind(), checkfirst=True)
    # El valor del enum de roles no se quita: PostgreSQL no sabe hacerlo sin
    # recrear el tipo entero y todo lo que lo usa. Sobra sin molestar.
