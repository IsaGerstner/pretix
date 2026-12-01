#
# T3 - Verificação e Validação (Pessoa 4)
# Testes de INTEGRAÇÃO da jornada "lista de espera" do Pretix.
#
# Aqui várias partes funcionam juntas: modelos, banco de dados, a tarefa de
# distribuição automática (assign_automatically) e as páginas do Django
# (checkout e formulário da lista de espera), usando o cliente de testes do
# Django, sem navegador.
# Os IDs (I01..I07) correspondem à tabela 4.2 do relatório.
#
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup
from django.test import TestCase
from django.utils.timezone import now
from django_scopes import scopes_disabled
from freezegun import freeze_time
from tests.presale.test_checkout import BaseCheckoutTestCase

from pretix.base.models import CartPosition, Order, Voucher, WaitingListEntry
from pretix.base.services.waitinglist import assign_automatically
from pretix.testutils.sessions import get_cart_session_key


class WaitingListJourneyT3(BaseCheckoutTestCase, TestCase):

    # ------------------------------------------------------------------
    # Funções auxiliares
    # ------------------------------------------------------------------
    def _set_quota(self, size):
        with scopes_disabled():
            self.quota_tickets.size = size
            self.quota_tickets.save()

    def _inscrever(self, email, **kwargs):
        with scopes_disabled():
            return WaitingListEntry.objects.create(
                event=self.event, item=self.ticket, email=email, **kwargs
            )

    def _voucher_da_lista(self):
        """Libera 1 vaga, inscreve um cliente e envia o voucher da lista de espera."""
        self._set_quota(1)
        wle = self._inscrever('cliente@example.com')
        with scopes_disabled():
            wle.send_voucher()
            wle.refresh_from_db()
        return wle.voucher

    def _comprar_com(self, voucher):
        """Coloca o ingresso no carrinho com o voucher e confirma o checkout."""
        # Depois de um pedido concluído o Pretix abre um carrinho novo na sessão,
        # então pegamos a chave do carrinho atual a cada compra.
        self.client.get('/%s/%s/' % (self.orga.slug, self.event.slug))
        self.session_key = get_cart_session_key(self.client, self.event)
        self._set_session('email', 'admin@localhost')
        with scopes_disabled():
            CartPosition.objects.create(
                event=self.event, cart_id=self.session_key, item=self.ticket,
                price=23, expires=now() + timedelta(minutes=10), voucher=voucher
            )
        self._set_payment()
        response = self.client.post(
            '/%s/%s/checkout/confirm/' % (self.orga.slug, self.event.slug), follow=True
        )
        return BeautifulSoup(response.content.decode(), "lxml")

    def _distribuir(self):
        """Roda a tarefa de distribuição automática de vagas (como o cron do Pretix)."""
        return assign_automatically.apply(args=(self.event.pk,)).get()

    # ------------------------------------------------------------------
    # I01 | RN01 | Particionamento: desempate por ordem de inscrição
    # ------------------------------------------------------------------
    def test_i01_desempate_mesma_prioridade_vai_para_mais_antiga(self):
        """3 inscrições com a MESMA prioridade, criadas em horários diferentes e
        fora da ordem de pk (a mais antiga não é a de menor pk). Com 1 vaga, o voucher
        tem que ir para a inscrição criada primeiro (critério 'created')."""
        self._set_quota(1)
        with freeze_time("2026-11-20 10:02:00"):
            terceira = self._inscrever('terceira@example.com', priority=0)
        with freeze_time("2026-11-20 10:00:00"):
            primeira = self._inscrever('primeira@example.com', priority=0)
        with freeze_time("2026-11-20 10:01:00"):
            segunda = self._inscrever('segunda@example.com', priority=0)

        assert self._distribuir() == 1

        with scopes_disabled():
            primeira.refresh_from_db()
            segunda.refresh_from_db()
            terceira.refresh_from_db()
            assert primeira.voucher is not None
            assert segunda.voucher is None
            assert terceira.voucher is None
            assert Voucher.objects.count() == 1

    # ------------------------------------------------------------------
    # I02 | RN04 | Particionamento: compra com o voucher dentro do prazo
    # ------------------------------------------------------------------
    def test_i02_compra_com_voucher_da_lista(self):
        v = self._voucher_da_lista()
        assert v.max_usages == 1
        assert v.block_quota is True
        assert v.item == self.ticket

        doc = self._comprar_com(v)

        assert len(doc.select(".thank-you")) == 1
        with scopes_disabled():
            assert Order.objects.count() == 1
            assert Voucher.objects.get(pk=v.pk).redeemed == 1
            assert Order.objects.get().positions.get().voucher == v

    # ------------------------------------------------------------------
    # I03 | RN04 | Particionamento: o mesmo voucher numa segunda compra
    # ------------------------------------------------------------------
    def test_i03_mesmo_voucher_segunda_compra_recusada(self):
        v = self._voucher_da_lista()
        doc = self._comprar_com(v)
        assert len(doc.select(".thank-you")) == 1

        # Aumenta a cota para garantir que a recusa vem do voucher (1 uso),
        # e não da falta de vaga.
        self._set_quota(5)

        doc = self._comprar_com(v)

        erros = " ".join(a.get_text(" ", strip=True) for a in doc.select(".alert-danger"))
        assert "voucher" in erros.lower()  # recusado por causa do voucher, não por outro motivo
        assert len(doc.select(".thank-you")) == 0
        with scopes_disabled():
            assert Order.objects.count() == 1
            assert Voucher.objects.get(pk=v.pk).redeemed == 1

    # ------------------------------------------------------------------
    # I04 | RN05 | Valor limite: compra no instante exato de valid_until
    # ------------------------------------------------------------------
    def test_i04_compra_no_instante_exato_do_vencimento(self):
        v = self._voucher_da_lista()
        limite = now().replace(microsecond=0) + timedelta(hours=1)
        with scopes_disabled():
            v.valid_until = limite
            v.save()

        with freeze_time(limite):
            assert now() == limite
            doc = self._comprar_com(v)

        assert len(doc.select(".thank-you")) == 1
        with scopes_disabled():
            assert Order.objects.count() == 1
            assert Voucher.objects.get(pk=v.pk).redeemed == 1

    # ------------------------------------------------------------------
    # I05 | RN05 | Valor limite: compra 1 minuto depois de valid_until
    # ------------------------------------------------------------------
    def test_i05_voucher_vencido_1_minuto(self):
        v = self._voucher_da_lista()
        limite = now().replace(microsecond=0) + timedelta(hours=1)
        with scopes_disabled():
            v.valid_until = limite
            v.save()

        with freeze_time(limite + timedelta(minutes=1)):
            doc = self._comprar_com(v)

        erros = " ".join(a.get_text(" ", strip=True) for a in doc.select(".alert-danger"))
        assert "This voucher is expired" in erros
        assert len(doc.select(".thank-you")) == 0
        with scopes_disabled():
            assert Order.objects.count() == 0
            assert Voucher.objects.get(pk=v.pk).redeemed == 0

    # ------------------------------------------------------------------
    # I06 | RN05 + RN01 | Particionamento: voucher vence e a vaga vai pro próximo
    # ------------------------------------------------------------------
    def test_i06_voucher_vencido_vaga_vai_para_proximo_da_fila(self):
        self._set_quota(1)
        inicio = datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc)
        with freeze_time(inicio):
            primeiro = self._inscrever('primeiro@example.com')
        with freeze_time(inicio + timedelta(minutes=1)):
            segundo = self._inscrever('segundo@example.com')

            # 1ª distribuição: o primeiro da fila recebe o voucher
            assert self._distribuir() == 1
        with scopes_disabled():
            primeiro.refresh_from_db()
            segundo.refresh_from_db()
            voucher_primeiro = primeiro.voucher
            assert voucher_primeiro is not None
            assert segundo.voucher is None

        # Enquanto o voucher do primeiro vale, ele reserva a vaga: ninguém mais recebe
        with freeze_time(voucher_primeiro.valid_until):
            assert self._distribuir() == 0
        with scopes_disabled():
            segundo.refresh_from_db()
            assert segundo.voucher is None

        # Voucher vence sem uso; a distribuição roda de novo
        with freeze_time(voucher_primeiro.valid_until + timedelta(minutes=1)):
            assert self._distribuir() == 1

        with scopes_disabled():
            primeiro.refresh_from_db()
            segundo.refresh_from_db()
            assert segundo.voucher is not None
            assert segundo.voucher != voucher_primeiro
            assert primeiro.voucher == voucher_primeiro  # o primeiro não ganha outro voucher
            assert Voucher.objects.count() == 2

    # ------------------------------------------------------------------
    # I07 | RN06 | Particionamento: inscrição duplicada pela página do evento
    # ------------------------------------------------------------------
    def test_i07_inscricao_duplicada_pela_pagina(self):
        self._set_quota(0)  # produto esgotado
        self.event.settings.set('waiting_list_enabled', True)
        url = '/%s/%s/waitinglist/?item=%d' % (self.orga.slug, self.event.slug, self.ticket.pk)
        dados = {'email': 'cliente@example.com', 'itemvar': str(self.ticket.pk)}

        primeira = self.client.post(url, dados)
        assert primeira.status_code == 302  # aceita e redireciona

        segunda = self.client.post(url, dados)
        assert segunda.status_code == 200  # volta para o formulário com erro
        assert 'You are already on this waiting list' in segunda.content.decode()

        with scopes_disabled():
            assert WaitingListEntry.objects.filter(email='cliente@example.com').count() == 1
