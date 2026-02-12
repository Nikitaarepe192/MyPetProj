import { useEffect, useMemo, useState } from "react";
import { Badge, Button, Card, Col, Input, Layout, List, Row, Space, Tag, Typography, message } from "antd";
import { CheckCircleOutlined, SyncOutlined } from "@ant-design/icons";
import { createOrdersWebSocket, fetchOrder, markPaid } from "./api";

const { Header, Content } = Layout;

function statusTag(status) {
  if (status === "paid") {
    return <Tag color="green">Оплачен</Tag>;
  }
  if (status === "awaiting_kaspi") {
    return <Tag color="gold">Ожидает Kaspi</Tag>;
  }
  return <Tag color="blue">В ожидании</Tag>;
}

export default function App() {
  const [orderNumber, setOrderNumber] = useState("");
  const [order, setOrder] = useState(null);
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const ws = createOrdersWebSocket((payload) => {
      setEvents((prev) => [payload, ...prev].slice(0, 20));
    });
    return () => ws.close();
  }, []);

  const totalItems = useMemo(() => {
    if (!order?.items) {
      return 0;
    }
    return order.items.reduce((acc, item) => acc + item.qty, 0);
  }, [order]);

  async function onFindOrder() {
    if (!orderNumber.trim()) {
      message.warning("Введите номер заказа");
      return;
    }
    setLoading(true);
    try {
      const data = await fetchOrder(orderNumber.trim());
      setOrder(data);
    } catch {
      message.error("Заказ не найден");
    } finally {
      setLoading(false);
    }
  }

  async function onManualPaid(method) {
    if (!order?.order_number) {
      message.warning("Сначала найдите заказ");
      return;
    }
    setLoading(true);
    try {
      const data = await markPaid(order.order_number, method);
      setOrder(data);
      message.success("Статус обновлен");
    } catch {
      message.error("Не удалось обновить статус");
    } finally {
      setLoading(false);
    }
  }

  return (
    <Layout style={{ minHeight: "100vh" }}>
      <Header style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <Typography.Title style={{ color: "#fff", margin: 0 }} level={4}>
          Sushi Admin
        </Typography.Title>
        <Badge count={events.length} color="#faad14" />
      </Header>
      <Content style={{ padding: 16 }}>
        <Row gutter={[16, 16]}>
          <Col xs={24} md={14}>
            <Card title="Поиск заказа">
              <Space.Compact style={{ width: "100%" }}>
                <Input
                  placeholder="Например SUSHI-20260212-1234"
                  value={orderNumber}
                  onChange={(event) => setOrderNumber(event.target.value)}
                />
                <Button loading={loading} onClick={onFindOrder} icon={<SyncOutlined />}>
                  Найти
                </Button>
              </Space.Compact>
            </Card>

            <Card style={{ marginTop: 16 }} title="Карточка заказа">
              {!order && <Typography.Text type="secondary">Выберите заказ</Typography.Text>}
              {order && (
                <Space direction="vertical" style={{ width: "100%" }}>
                  <Typography.Text strong>Номер: {order.order_number}</Typography.Text>
                  <Typography.Text>Сумма: {order.total_price} {order.currency}</Typography.Text>
                  <Typography.Text>Позиции: {totalItems}</Typography.Text>
                  {statusTag(order.status)}
                  <List
                    size="small"
                    dataSource={order.items}
                    renderItem={(item) => (
                      <List.Item>
                        {item.name} x{item.qty} = {item.amount} {order.currency}
                      </List.Item>
                    )}
                  />
                  <Space>
                    <Button icon={<CheckCircleOutlined />} onClick={() => onManualPaid("kaspi")}>Kaspi paid</Button>
                    <Button icon={<CheckCircleOutlined />} onClick={() => onManualPaid("card")}>Card paid</Button>
                  </Space>
                </Space>
              )}
            </Card>
          </Col>

          <Col xs={24} md={10}>
            <Card title="Realtime события (Redis + WebSocket)">
              <List
                bordered
                dataSource={events}
                renderItem={(event) => <List.Item>{event}</List.Item>}
                locale={{ emptyText: "Событий пока нет" }}
              />
            </Card>
          </Col>
        </Row>
      </Content>
    </Layout>
  );
}
