"""Add pure-SQL fold_vietnamese(TEXT) function for accent-insensitive search."""

from alembic import op

revision = "0015_add_fold_vietnamese"
down_revision = "0014_rfq_activity_logs"
branch_labels = None
depends_on = None

# Verified 1-to-1 mapping (191 chars each): all Vietnamese NFC letters plus Latin accents.
_SRC = (
    "ÀÁÂÃÄÅÈÉÊËÌÍÎÏÒÓÔÕÖÙÚÛÜÝ"
    "àáâãäåèéêëìíîïòóôõöùúûüýÿ"
    "ĀāĂăĄąĐđĒēĔĕĖėĘęĚěĨĩĪīĬĭĮįİ"
    "ŌōŎŏŐőŨũŪūŬŭŮůŰűŲųŶŷŸƠơƯư"
    "ẠạẢảẤấẦầẨẩẪẫẬậẮắẰằẲẳẴẵẶặ"
    "ẸẹẺẻẼẽẾếỀềỂểỄễỆệ"
    "ỈỉỊị"
    "ỌọỎỏỐốỒồỔổỖỗỘộỚớỜờỞởỠỡỢợ"
    "ỤụỦủỨứỪừỬửỮữỰự"
    "ỲỳỴỵỶỷỸỹ"
)
_DST = (
    "aaaaaaeeeeiiiiooooouuuuy"
    "aaaaaaeeeeiiiiooooouuuuyy"
    "aaaaaaddeeeeeeeeeeiiiiiiiii"
    "oooooouuuuuuuuuuuuyyyoouu"
    "aaaaaaaaaaaaaaaaaaaaaaaa"
    "eeeeeeeeeeeeeeee"
    "iiii"
    "oooooooooooooooooooooooo"
    "uuuuuuuuuuuuuu"
    "yyyyyyyy"
)


def upgrade() -> None:
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION fold_vietnamese(input TEXT) RETURNS TEXT
        LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
            SELECT lower(translate(normalize(input, NFC), '{_SRC}', '{_DST}'));
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS fold_vietnamese(TEXT);")
