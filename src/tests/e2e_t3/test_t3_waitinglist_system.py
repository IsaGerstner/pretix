"""
T3 V&V - Testes de sistema (E2E) da jornada "lista de espera" do Pretix.

Casos de teste da tabela da Pessoa 3:
  S01 - Fluxo principal: produto esgotado, cliente entra na lista de espera.
  S02 - RN04: cliente usa o voucher recebido da lista de espera e compra o ingresso.
  S03 - RN05: cliente tenta usar um voucher da lista de espera que ja venceu.
"""
from datetime import timedelta

import pytest
from django.utils.timezone import now
from django_scopes import scopes_disabled
from playwright.sync_api import Page, expect

from pretix.base.models import Order, Quota, Voucher, WaitingListEntry


def _liberar_vaga_e_enviar_voucher(event, item, email="cliente@example.com"):
    """Prepara o cenario no banco: libera 1 vaga, inscreve o cliente na lista
    de espera e faz o Pretix enviar o voucher (como a tarefa automatica faria)."""
    with scopes_disabled():
        event.settings.set("payment_banktransfer__enabled", True)
        quota = Quota.objects.get(event=event, items=item)
        quota.size = 1
        quota.save()
        wle = WaitingListEntry.objects.create(event=event, item=item, email=email)
        wle.send_voucher()
        wle.refresh_from_db()
        return wle.voucher


@pytest.mark.django_db
def test_s01_cliente_entra_na_lista_de_espera(page: Page, live_server_url, organizer, event,
                                              item_sold_out_with_waitinglist):
    page.goto(f"{live_server_url}/{organizer.slug}/{event.slug}/")
    item_row = page.locator(".product-row", has_text="Sold Out Concert")
    expect(item_row).to_be_visible()
    item_row.get_by_role("link", name="waiting list").click()
    page.get_by_label("Email").first.fill("cliente@example.com")
    page.get_by_role("button", name="Add me to the list").click()
    expect(page.locator(".alert-success")).to_be_visible()
    with scopes_disabled():
        assert WaitingListEntry.objects.filter(email="cliente@example.com").count() == 1


@pytest.mark.django_db
def test_s02_cliente_compra_com_voucher_da_lista(page: Page, live_server_url, organizer, event,
                                                 item_sold_out_with_waitinglist):
    voucher = _liberar_vaga_e_enviar_voucher(event, item_sold_out_with_waitinglist)

    # 1. Cliente abre o link do voucher recebido por e-mail
    page.goto(f"{live_server_url}/{organizer.slug}/{event.slug}/redeem?voucher={voucher.code}")
    expect(page.get_by_role("heading", name="Voucher redemption")).to_be_visible()
    expect(page.locator(".product-row", has_text="Sold Out Concert")).to_be_visible()
    page.get_by_role("button", name="Add to cart").click()

    # 2. Carrinho -> checkout
    page.locator(".checkout-button-primary button").click()

    # 3. Seus dados (e-mail)
    page.wait_for_url("**/checkout/questions/**")
    page.fill("input[name=email]", "cliente@example.com")
    page.get_by_role("button", name="Continue").click()

    # 4. Pagamento (transferencia bancaria)
    page.wait_for_url("**/checkout/payment/**")
    page.locator("input[name=payment][value=banktransfer]").check()
    page.get_by_role("button", name="Continue").click()

    # 5. Revisao e confirmacao
    page.wait_for_url("**/checkout/confirm/**")
    expect(page.get_by_text(f"Voucher code used: {voucher.code}")).to_be_visible()
    page.get_by_role("button", name="Place binding order").click()

    # 6. Pagina de pedido confirmado
    page.wait_for_url("**/order/**", timeout=30000)
    expect(page.locator(".thank-you")).to_be_visible()

    with scopes_disabled():
        assert Order.objects.filter(event=event).count() == 1
        assert Voucher.objects.get(pk=voucher.pk).redeemed == 1


@pytest.mark.django_db
def test_s03_cliente_tenta_usar_voucher_vencido(page: Page, live_server_url, organizer, event,
                                                item_sold_out_with_waitinglist):
    voucher = _liberar_vaga_e_enviar_voucher(event, item_sold_out_with_waitinglist)
    with scopes_disabled():
        voucher.valid_until = now() - timedelta(minutes=1)
        voucher.save()

    page.goto(f"{live_server_url}/{organizer.slug}/{event.slug}/redeem?voucher={voucher.code}")

    expect(page.locator(".alert-danger")).to_contain_text("This voucher is expired.")
    expect(page.get_by_role("heading", name="Voucher redemption")).to_have_count(0)

    with scopes_disabled():
        assert Order.objects.filter(event=event).count() == 0
        assert Voucher.objects.get(pk=voucher.pk).redeemed == 0
