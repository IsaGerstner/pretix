#
# T3 - Verificação e Validação (Pessoa 4)
# Testes UNITÁRIOS da jornada "lista de espera" do Pretix.
#
# Cada teste chama diretamente um método do modelo WaitingListEntry
# (send_voucher / clean_duplicate) e confere uma única regra de negócio.
# Os IDs (U01..U07) correspondem à tabela 4.2 do relatório.
#
from datetime import timedelta

import pytest
from django.core import mail as djmail
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils.timezone import now
from django_scopes import scope
from freezegun import freeze_time

from pretix.base.models import (
    Event, Item, Organizer, Quota, Voucher, WaitingListEntry,
)
from pretix.base.models.waitinglist import WaitingListException


class WaitingListUnitT3(TestCase):
    def setUp(self):
        self.o = Organizer.objects.create(name='Dummy', slug='dummy')
        self.event = Event.objects.create(
            organizer=self.o, name='Dummy', slug='dummy',
            date_from=now(), live=True
        )
        djmail.outbox = []
        with scope(organizer=self.o):
            self.item = Item.objects.create(event=self.event, name="Ticket", default_price=23, admission=True)
            self.item_b = Item.objects.create(event=self.event, name="VIP Ticket", default_price=50, admission=True)
            # Cota com exatamente 1 vaga (fronteira inferior da partição "há vaga")
            self.quota = Quota.objects.create(name="Test", size=1, event=self.event)
            self.quota.items.add(self.item)

    # ------------------------------------------------------------------
    # RN02 - só envia voucher se houver pelo menos 1 vaga
    # ------------------------------------------------------------------
    def test_u01_cota_com_exatamente_1_vaga(self):
        """U01 | RN02 | Valor limite: cota com 1 vaga -> voucher é criado.
        O Pretix já testa o outro lado da fronteira (0 vagas, test_send_unavailable)."""
        with scope(organizer=self.o):
            wle = WaitingListEntry.objects.create(event=self.event, item=self.item, email='a@example.com')
            wle.send_voucher()
            wle.refresh_from_db()

            assert wle.voucher is not None
            assert Voucher.objects.filter(pk=wle.voucher.pk).exists()
            assert wle.voucher.item == self.item
            # O e-mail com o voucher é enviado ao cliente
            assert len(djmail.outbox) == 1
            assert djmail.outbox[0].to == ['a@example.com']

    # ------------------------------------------------------------------
    # RN05 - validade do voucher = waiting_list_hours (mínimo 1 h)
    # ------------------------------------------------------------------
    @freeze_time("2026-11-20 10:00:00")
    def test_u02_validade_minima_1_hora(self):
        """U02 | RN05 | Valor limite: waiting_list_hours = 1 (mínimo permitido)."""
        with scope(organizer=self.o):
            self.event.settings.set('waiting_list_hours', 1)
            wle = WaitingListEntry.objects.create(event=self.event, item=self.item, email='a@example.com')
            wle.send_voucher()
            wle.refresh_from_db()

            assert wle.voucher.valid_until == now() + timedelta(hours=1)

    # ------------------------------------------------------------------
    # RN06 - limite de inscrições sem voucher por e-mail/produto
    # ------------------------------------------------------------------
    def test_u03_limite_1_com_1_inscricao_case_insensitive(self):
        """U03 | RN06 | Valor limite: limite 1, e-mail já tem 1 inscrição.
        A nova tentativa usa maiúsculas diferentes e mesmo assim é recusada."""
        with scope(organizer=self.o):
            assert self.event.settings.waiting_list_limit_per_user == 1  # valor padrão
            WaitingListEntry.objects.create(event=self.event, item=self.item, email='cliente@example.com')

            with pytest.raises(ValidationError):
                WaitingListEntry.clean_duplicate(
                    self.event, 'Cliente@example.com', self.item, None, None, None
                )

    def test_u04_limite_2_com_1_inscricao(self):
        """U04 | RN06 | Valor limite: limite 2, e-mail tem 1 inscrição -> aceita (limite - 1)."""
        with scope(organizer=self.o):
            self.event.settings.set('waiting_list_limit_per_user', 2)
            WaitingListEntry.objects.create(event=self.event, item=self.item, email='cliente@example.com')

            # Não deve levantar exceção
            WaitingListEntry.clean_duplicate(
                self.event, 'cliente@example.com', self.item, None, None, None
            )

    def test_u05_limite_2_com_2_inscricoes(self):
        """U05 | RN06 | Valor limite: limite 2, e-mail já tem 2 inscrições -> 3ª recusada."""
        with scope(organizer=self.o):
            self.event.settings.set('waiting_list_limit_per_user', 2)
            WaitingListEntry.objects.create(event=self.event, item=self.item, email='cliente@example.com')
            WaitingListEntry.objects.create(event=self.event, item=self.item, email='cliente@example.com')

            with pytest.raises(ValidationError):
                WaitingListEntry.clean_duplicate(
                    self.event, 'cliente@example.com', self.item, None, None, None
                )

    # ------------------------------------------------------------------
    # RN08 - inscrição anonimizada não recebe voucher
    # ------------------------------------------------------------------
    def test_u06_inscricao_anonimizada(self):
        """U06 | RN08 | Particionamento: e-mail sem '@' (anonimizado) -> exceção, nenhum voucher."""
        with scope(organizer=self.o):
            wle = WaitingListEntry.objects.create(event=self.event, item=self.item, email='anonimizado')

            with pytest.raises(WaitingListException, match='anonymized'):
                wle.send_voucher()

            wle.refresh_from_db()
            assert wle.voucher is None
            assert Voucher.objects.count() == 0
            assert len(djmail.outbox) == 0

    # ------------------------------------------------------------------
    # RN06 - clean_duplicate só conta inscrições SEM voucher
    # ------------------------------------------------------------------
    def test_u07_inscricao_que_ja_recebeu_voucher_nao_conta_no_limite(self):
        """U07 | RN06 | Particionamento: limite 1; a inscrição existente já recebeu voucher.
        Como clean_duplicate só conta inscrições sem voucher, uma nova inscrição
        do mesmo e-mail é aceita, tanto para o mesmo produto (A) quanto para outro (B)."""
        with scope(organizer=self.o):
            wle = WaitingListEntry.objects.create(event=self.event, item=self.item, email='cliente@example.com')
            wle.send_voucher()
            wle.refresh_from_db()
            assert wle.voucher is not None

            # Mesmo produto A: aceita porque a inscrição anterior já tem voucher
            WaitingListEntry.clean_duplicate(
                self.event, 'cliente@example.com', self.item, None, None, None
            )
            # Produto B: aceita (combinação produto/e-mail diferente)
            WaitingListEntry.clean_duplicate(
                self.event, 'cliente@example.com', self.item_b, None, None, None
            )
