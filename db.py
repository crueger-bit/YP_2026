from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, ROUND_DOWN
import psycopg
from psycopg import sql

CENT = Decimal('0.01')
CATALOGS = {'categories': 'category_id', 'brands': 'brand_id',
            'sizes': 'size_id', 'colors': 'color_id', 'suppliers': 'supplier_id'}


def money(value):
    try:
        result = Decimal(str(value).strip().replace(',', '.'))
        if not result.is_finite() or result < 0 or result > Decimal('9999999999.99') or result != result.quantize(CENT):
            raise ValueError
        return result
    except (InvalidOperation, ValueError):
        raise ValueError('Введите неотрицательную сумму с точностью до копеек') from None


def percent(value):
    amount = money(value)
    if amount > 100:
        raise ValueError('Процент не может превышать 100')
    return amount


def quantity(value):
    try:
        n = int(str(value).strip())
        if str(n) != str(value).strip() or not 0 < n <= 2147483647:
            raise ValueError
        return n
    except ValueError:
        raise ValueError('Количество должно быть положительным целым числом') from None


def cents(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def line_amount(price, count, discount):
    return cents(price * count * (100 - discount) / 100)


def sale_totals(gross, discount, requested, balance, accrual, maximum, has_customer):
    order_amount = cents(gross * discount / 100)
    net = gross - order_amount
    if not has_customer and requested:
        raise ValueError('Использовать бонусы можно только при указании покупателя')
    limit = min(max(Decimal('0.00'), balance), (net * maximum / 100).quantize(CENT, rounding=ROUND_DOWN))
    if requested > limit:
        raise ValueError(f'Можно списать не более {limit:.2f} бонусов')
    paid = net - requested
    earned = cents(paid * accrual / 100) if has_customer else Decimal('0.00')
    return order_amount, paid, earned, limit


def return_share(amount, previous, count, total):
    return cents(amount * (previous + count) / total) - cents(amount * previous / total)


def allocations(total, weights):
    if not weights:
        return []
    total = cents(total)
    weight_total = sum(weights)
    if not weight_total:
        return [Decimal('0.00')] * len(weights)
    remaining = total
    capacity = weight_total
    shares = []
    for weight in weights[:-1]:
        capacity -= weight
        share = cents(total * weight / weight_total)
        lower = max(Decimal('0.00'), remaining - capacity)
        upper = min(weight, remaining)
        share = max(lower, min(upper, share))
        shares.append(share)
        remaining -= share
    return shares + [remaining]


class Store:
    def __init__(self, password=None):
        self.password = password

    def connect(self, admin=False):
        return psycopg.connect(
            host='127.0.0.1',
            port=5432,
            dbname='clothes_store',
            user='clothes_admin' if admin else 'clothes_app',
            password=None if admin else self.password,
            connect_timeout=6
        )

    @staticmethod
    def access(conn, user_id, admin=False):
        row = conn.execute('''
            SELECT r.name,u.employee_id FROM users u
            JOIN roles r ON r.role_id=u.role_id
            JOIN employees e ON e.employee_id=u.employee_id
            WHERE u.user_id=%s AND NOT u.is_blocked AND e.is_active
        ''', (user_id,)).fetchone()
        if not row or row[0] not in ('Администратор', 'Продавец'):
            raise PermissionError('Учетная запись недоступна')
        if admin and row[0] != 'Администратор':
            raise PermissionError('Действие доступно только администратору')
        return row

    def query(self, statement, params=(), user_id=None, admin=False):
        with self.connect() as conn:
            self.access(conn, user_id, admin)
            return conn.execute(statement, params).fetchall()

    def catalogs(self, user_id, only=None):
        tables = CATALOGS if only is None else {only: CATALOGS[only]}
        with self.connect() as conn:
            self.access(conn, user_id)
            return {name: conn.execute(sql.SQL('SELECT {}, name FROM {} ORDER BY name').format(
                    sql.Identifier(pk), sql.Identifier(name))).fetchall() for name, pk in tables.items()}

    def catalog_save(self, user_id, table, name, pk=None, phone=None, email=None):
        if table not in CATALOGS:
            raise ValueError('Неизвестный справочник')
        name = name.strip()
        if not name:
            raise ValueError('Введите название')
        col = CATALOGS[table]
        with self.connect() as conn:
            self.access(conn, user_id, True)
            if table == 'suppliers':
                if pk:
                    changed = conn.execute('UPDATE suppliers SET name=%s, phone=%s, email=%s WHERE supplier_id=%s',
                                           (name, phone or None, email or None, pk))
                    if not changed.rowcount:
                        raise ValueError('Запись справочника не найдена')
                else:
                    conn.execute('INSERT INTO suppliers(name, phone, email) VALUES (%s,%s,%s)',
                                 (name, phone or None, email or None))
            elif pk:
                changed = conn.execute(sql.SQL('UPDATE {} SET name=%s WHERE {}=%s').format(
                    sql.Identifier(table), sql.Identifier(col)), (name, pk))
                if not changed.rowcount:
                    raise ValueError('Запись справочника не найдена')
            else:
                conn.execute(sql.SQL('INSERT INTO {}(name) VALUES (%s)').format(
                    sql.Identifier(table)), (name,))

    def catalog_delete(self, user_id, table, pk):
        dependencies = {
            'categories': ('category_id', 'products', 'category_id'),
            'brands': ('brand_id', 'products', 'brand_id'),
            'sizes': ('size_id', 'product_variants', 'size_id'),
            'colors': ('color_id', 'product_variants', 'color_id'),
            'suppliers': ('supplier_id', 'supplies', 'supplier_id'),
        }
        if table not in dependencies:
            raise ValueError('Неизвестный справочник')
        key, child_table, child_key = dependencies[table]
        with self.connect() as conn:
            self.access(conn, user_id, True)
            existing = conn.execute(sql.SQL('SELECT name FROM {} WHERE {}=%s FOR UPDATE').format(
                sql.Identifier(table), sql.Identifier(key)), (pk,)).fetchone()
            if not existing:
                raise ValueError('Запись уже удалена или не найдена')
            linked = conn.execute(sql.SQL('SELECT 1 FROM {} WHERE {}=%s LIMIT 1').format(
                sql.Identifier(child_table), sql.Identifier(child_key)), (pk,)).fetchone()
            if linked:
                raise ValueError('Запись используется в товарах или операциях. Удалять её нельзя.')
            conn.execute(sql.SQL('DELETE FROM {} WHERE {}=%s').format(
                sql.Identifier(table), sql.Identifier(key)), (pk,))

    def products(self, user_id):
        with self.connect() as conn:
            role, _ = self.access(conn, user_id)
            conn.execute("UPDATE reservations SET status='expired' WHERE status='active' AND expires_at<=CURRENT_TIMESTAMP")
            rows = conn.execute('''
                SELECT v.variant_id, v.product_id, v.sku, p.name, ca.name,
                       COALESCE(b.name,''), z.name, co.name,
                       v.purchase_price, v.price, COALESCE(st.stock_quantity,0),
                       COALESCE(st.reserved_quantity,0),COALESCE(st.available_quantity,0)
                FROM product_variants v JOIN products p ON p.product_id=v.product_id
                JOIN categories ca ON ca.category_id=p.category_id
                LEFT JOIN brands b ON b.brand_id=p.brand_id
                JOIN sizes z ON z.size_id=v.size_id JOIN colors co ON co.color_id=v.color_id
                LEFT JOIN product_stock st ON st.variant_id=v.variant_id
                ORDER BY p.name,z.name,co.name
            ''').fetchall()
            if role != 'Администратор':
                rows = [r[:8] + (None,) + r[9:] for r in rows]
            return rows

    def models(self, user_id):
        return self.query('''SELECT p.product_id,p.name,c.name,COALESCE(b.name,''),p.category_id,p.brand_id
                              FROM products p JOIN categories c ON c.category_id=p.category_id
                              LEFT JOIN brands b ON b.brand_id=p.brand_id ORDER BY p.name''', user_id=user_id)

    def save_product_card(self, user_id, model_id, model, variants, deleted):
        name = model['name'].strip()
        if not name or not model['category_id']:
            raise ValueError('Укажите название модели и категорию')
        if not variants:
            raise ValueError('Добавьте хотя бы один вариант товара')
        skus = [v['sku'].strip() for v in variants]
        if any(not s for s in skus) or len(skus) != len(set(skus)):
            raise ValueError('Артикулы должны быть заполнены и не повторяться')
        combinations = [(v.get('size_id'), v.get('color_id')) for v in variants]
        if len(set(combinations)) != len(combinations):
            raise ValueError('В модели уже есть вариант с таким размером и цветом')
        with self.connect() as conn:
            self.access(conn, user_id, True)
            if model_id:
                result = conn.execute('''UPDATE products SET name=%s, category_id=%s, brand_id=%s
                     WHERE product_id=%s RETURNING product_id''',
                     (name, model['category_id'], model.get('brand_id'), model_id)).fetchone()
                if not result:
                    raise ValueError('Модель не найдена')
            else:
                model_id = conn.execute('''INSERT INTO products(name,category_id,brand_id)
                    VALUES (%s,%s,%s) RETURNING product_id''',
                    (name, model['category_id'], model.get('brand_id'))).fetchone()[0]
            if deleted:
                self._delete_unused_variants(conn, model_id, deleted)
            for v in variants:
                required = (v.get('sku'), v.get('size_id'), v.get('color_id'))
                if not all(required):
                    raise ValueError('Артикул, размер и цвет обязательны')
                params = (v['sku'].strip(), v['size_id'], v['color_id'],
                          money(v['purchase_price']), money(v['price']))
                if v.get('variant_id'):
                    changed = conn.execute('''UPDATE product_variants SET sku=%s,
                        size_id=%s, color_id=%s, purchase_price=%s, price=%s
                        WHERE variant_id=%s AND product_id=%s RETURNING variant_id''',
                        params+(v['variant_id'], model_id)).fetchone()
                    if not changed:
                        raise ValueError('Вариант не принадлежит модели')
                else:
                    conn.execute('''INSERT INTO product_variants
                        (sku,size_id,color_id,purchase_price,price,product_id)
                        VALUES (%s,%s,%s,%s,%s,%s)''', params+(model_id,))
            return model_id

    @staticmethod
    def _delete_unused_variants(conn, model_id, ids):
        for vid in sorted(ids):
            for table in ('supply_items', 'sale_items', 'reservation_items'):
                found = conn.execute(sql.SQL('SELECT 1 FROM {} WHERE variant_id=%s LIMIT 1').format(
                     sql.Identifier(table)), (vid,)).fetchone()
                if found:
                    raise ValueError('Товар участвовал в операциях. Удалить его нельзя, история должна сохраниться')
            removed = conn.execute('DELETE FROM product_variants WHERE variant_id=%s AND product_id=%s',
                         (vid, model_id))
            if removed.rowcount != 1:
                raise ValueError('Вариант товара не найден')

    def delete_product(self, user_id, model_id, variant_id=None):
        with self.connect() as conn:
            self.access(conn, user_id, True)
            ids = [row[0] for row in conn.execute('''SELECT variant_id FROM product_variants
                          WHERE product_id=%s ORDER BY variant_id FOR UPDATE''', (model_id,))]
            if not ids:
                raise ValueError('В модели нет вариантов или модель не найдена')
            if variant_id is not None:
                if variant_id not in ids:
                    raise ValueError('Вариант не найден')
                ids = [variant_id]
            self._delete_unused_variants(conn, model_id, ids)
            remaining = conn.execute('SELECT 1 FROM product_variants WHERE product_id=%s LIMIT 1',
                                     (model_id,)).fetchone()
            if not remaining:
                conn.execute('DELETE FROM products WHERE product_id=%s', (model_id,))

    def customers(self, user_id):
        return self.query('''SELECT c.customer_id,c.full_name,COALESCE(c.phone,''),COALESCE(c.email,''),
                              COALESCE(b.bonus_balance,0),
                              (SELECT COUNT(*) FROM sales s WHERE s.customer_id=c.customer_id)
                              FROM customers c LEFT JOIN customer_bonus_balance b ON b.customer_id=c.customer_id
                              ORDER BY c.full_name''', user_id=user_id)

    def customer_save(self, user_id, pk, name, phone, email):
        if not name.strip():
            raise ValueError('ФИО покупателя обязательно')
        with self.connect() as conn:
            self.access(conn, user_id)
            if pk:
                changed = conn.execute('UPDATE customers SET full_name=%s,phone=%s,email=%s WHERE customer_id=%s',
                                       (name.strip(), phone.strip() or None, email.strip() or None, pk))
                if not changed.rowcount:
                    raise ValueError('Покупатель не найден. Обновите список')
            else:
                conn.execute('INSERT INTO customers(full_name,phone,email) VALUES (%s,%s,%s)',
                             (name.strip(), phone.strip() or None, email.strip() or None))

    def customer_history(self, user_id, customer_id):
        return (self.query('''SELECT sale_id,sold_at,total_amount,bonuses_used,bonuses_earned FROM sales
                              WHERE customer_id=%s ORDER BY sold_at DESC''', (customer_id,), user_id),
                self.query('''SELECT created_at,amount,description FROM bonus_transactions
                              WHERE customer_id=%s ORDER BY created_at DESC''', (customer_id,), user_id))

    def loyalty(self, user_id):
        rows = self.query('SELECT accrual_percent,max_payment_percent FROM loyalty_settings WHERE settings_id=1',
                          user_id=user_id)
        return rows[0] if rows else (Decimal('5.00'), Decimal('30.00'))

    def set_loyalty(self, user_id, accrual, maximum):
        a, m = percent(accrual), percent(maximum)
        with self.connect() as conn:
            self.access(conn, user_id, True)
            conn.execute('''INSERT INTO loyalty_settings(settings_id,accrual_percent,max_payment_percent)
                VALUES (1,%s,%s) ON CONFLICT (settings_id) DO UPDATE
                SET accrual_percent=EXCLUDED.accrual_percent,
                    max_payment_percent=EXCLUDED.max_payment_percent''', (a, m))

    def supply_list(self, user_id):
        return self.query('''SELECT s.supply_id,s.supplied_at,p.name,e.full_name,
                              COUNT(i.supply_item_id),COALESCE(SUM(i.quantity*i.purchase_price),0)
                              FROM supplies s JOIN suppliers p ON p.supplier_id=s.supplier_id
                              JOIN employees e ON e.employee_id=s.employee_id
                              LEFT JOIN supply_items i ON i.supply_id=s.supply_id
                              GROUP BY s.supply_id,p.name,e.full_name ORDER BY s.supply_id DESC''',
                          user_id=user_id, admin=True)

    def save_supply(self, user_id, supplier_id, lines, when=None):
        if not supplier_id or not lines:
            raise ValueError('Выберите поставщика и добавьте товары')
        with self.connect() as conn:
            _, employee = self.access(conn, user_id, True)
            date = when or datetime.now()
            supply_id = conn.execute('''INSERT INTO supplies(supplier_id,employee_id,supplied_at)
                VALUES (%s,%s,%s) RETURNING supply_id''', (supplier_id, employee, date)).fetchone()[0]
            seen = set()
            for row in lines:
                var = int(row['variant_id'])
                if var in seen:
                    raise ValueError('Один вариант не должен повторяться в поставке')
                seen.add(var)
                q, p = quantity(row['quantity']), money(row['purchase_price'])
                conn.execute('''INSERT INTO supply_items(supply_id,variant_id,quantity,purchase_price)
                    VALUES (%s,%s,%s,%s)''', (supply_id, var, q, p))
                conn.execute('UPDATE product_variants SET purchase_price=%s WHERE variant_id=%s', (p, var))
            return supply_id

    def sale_list(self, user_id):
        return self.query('''SELECT s.sale_id,s.sold_at,COALESCE(c.full_name,'Без покупателя'),
                              e.full_name,s.total_amount,s.bonuses_used,s.bonuses_earned
                              FROM sales s LEFT JOIN customers c ON c.customer_id=s.customer_id
                              JOIN employees e ON e.employee_id=s.employee_id
                              ORDER BY s.sale_id DESC''', user_id=user_id)

    def sale_items(self, user_id, sale_id):
        return self.query('''SELECT si.sale_item_id,v.sku,p.name,z.name,co.name,si.quantity,
                              si.unit_price,si.discount_percent,si.paid_amount,
                              si.bonuses_used,si.bonuses_earned,
                              COALESCE((SELECT SUM(ri.quantity) FROM return_items ri
                                        WHERE ri.sale_item_id=si.sale_item_id),0)
                              FROM sale_items si JOIN product_variants v ON v.variant_id=si.variant_id
                              JOIN products p ON p.product_id=v.product_id
                              JOIN sizes z ON z.size_id=v.size_id JOIN colors co ON co.color_id=v.color_id
                              WHERE si.sale_id=%s ORDER BY si.sale_item_id''', (sale_id,), user_id)

    def _bonus_balance(self, conn, customer_id):
        row = conn.execute('SELECT COALESCE(SUM(amount),0) FROM bonus_transactions WHERE customer_id=%s',
                           (customer_id,)).fetchone()
        return row[0] if row else Decimal('0.00')

    def save_sale(self, user_id, customer_id, lines, order_discount, bonus_request, reservation_id=None, expected=None):
        if not lines:
            raise ValueError('Добавьте хотя бы один товар')
        disc = percent(order_discount)
        requested = money(bonus_request)
        with self.connect() as conn:
            _, emp_id = self.access(conn, user_id)
            customer_id = customer_id or None
            if reservation_id:
                reserve = conn.execute('''SELECT customer_id FROM reservations
                    WHERE reservation_id=%s AND status='active' AND expires_at>CURRENT_TIMESTAMP
                    FOR UPDATE''', (reservation_id,)).fetchone()
                if not reserve:
                    raise ValueError('Резерв уже отменён, завершён или срок истёк')
                if customer_id != reserve[0]:
                    raise ValueError('Покупатель должен совпадать с покупателем резерва')
                booked = dict(conn.execute('''SELECT variant_id,quantity FROM reservation_items
                    WHERE reservation_id=%s''', (reservation_id,)).fetchall())
                ordered = {int(r['variant_id']): quantity(r['quantity']) for r in lines}
                if booked != ordered:
                    raise ValueError('Продажа из резерва должна содержать все его позиции и количества')
            ids = [int(row['variant_id']) for row in lines]
            if len(ids) != len(set(ids)):
                raise ValueError('Один товар не должен повторяться в продаже')
            locked = conn.execute('SELECT variant_id FROM product_variants WHERE variant_id=ANY(%s) ORDER BY variant_id FOR UPDATE',
                                  (ids,)).fetchall()
            if len(ids) != len(locked):
                raise ValueError('Товар не найден')
            pricing = {}
            for r in conn.execute('''SELECT v.variant_id,v.price,st.stock_quantity,st.reserved_quantity,
                                           st.available_quantity,v.sku FROM product_variants v
                JOIN product_stock st ON st.variant_id=v.variant_id WHERE v.variant_id=ANY(%s)''', (ids,)):
                pricing[r[0]] = r
            prepared = []
            for line in lines:
                vid = int(line['variant_id'])
                q = quantity(line['quantity'])
                rate = percent(line.get('discount', '0'))
                rec = pricing[vid]
                allowed = rec[4] + (q if reservation_id else 0)
                if q > allowed:
                    raise ValueError(f'Недостаточно товара {rec[5]}: запрос {q}, остаток {rec[2]}, '
                                     f'резерв {rec[3]}, доступно {rec[4]}')
                if 'expected_price' in line and line['expected_price'] != rec[1]:
                    raise ValueError(f'Цена товара {rec[5]} изменилась. Откройте оформление продажи заново')
                gross = line_amount(rec[1], q, rate)
                prepared.append({'id':vid,'quantity':q,'price':rec[1], 'discount':rate, 'gross':gross})
            gross_list = [r['gross'] for r in prepared]
            overall = sum(gross_list)
            settings = conn.execute('SELECT accrual_percent,max_payment_percent FROM loyalty_settings WHERE settings_id=1').fetchone()
            accrue, maximum = settings if settings else (Decimal('5'),Decimal('30'))
            if customer_id:
                if not conn.execute('SELECT customer_id FROM customers WHERE customer_id=%s FOR UPDATE', (customer_id,)).fetchone():
                    raise ValueError('Покупатель не найден')
            balance = self._bonus_balance(conn, customer_id) if customer_id else Decimal('0')
            order_amount, paid, earned, _ = sale_totals(overall, disc, requested, balance, accrue, maximum, bool(customer_id))
            if expected is not None and (paid, earned) != expected:
                raise ValueError('Итог продажи изменился. Откройте оформление заново и проверьте расчёт')
            sale_id = conn.execute('''INSERT INTO sales
                (customer_id,employee_id,bonuses_used,order_discount_amount,bonuses_earned,total_amount)
                VALUES (%s,%s,%s,%s,%s,%s) RETURNING sale_id''',
                (customer_id,emp_id,requested,order_amount,earned,paid)).fetchone()[0]
            if reservation_id:
                conn.execute('''UPDATE reservations SET status='completed',sale_id=%s
                    WHERE reservation_id=%s''', (sale_id,reservation_id))
            order_alloc = allocations(order_amount, gross_list)
            net = [g - d for g,d in zip(gross_list, order_alloc)]
            used_alloc = allocations(requested, net)
            paid_alloc = [n-u for n,u in zip(net,used_alloc)]
            earned_alloc = allocations(earned, paid_alloc)
            for index, row in enumerate(prepared):
                conn.execute('''INSERT INTO sale_items
                    (sale_id,variant_id,quantity,unit_price,discount_percent,
                     order_discount_amount,bonuses_used,bonuses_earned,paid_amount)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                    (sale_id,row['id'],row['quantity'],row['price'],row['discount'],
                     order_alloc[index],used_alloc[index],earned_alloc[index],paid_alloc[index]))
            if customer_id and requested:
                conn.execute('''INSERT INTO bonus_transactions
                    (customer_id,employee_id,sale_id,amount,description) VALUES (%s,%s,%s,%s,%s)''',
                    (customer_id,emp_id,sale_id,-requested,'Списание бонусов за продажу'))
            if customer_id and earned:
                conn.execute('''INSERT INTO bonus_transactions
                    (customer_id,employee_id,sale_id,amount,description) VALUES (%s,%s,%s,%s,%s)''',
                    (customer_id,emp_id,sale_id,earned,'Начисление бонусов за продажу'))
            return sale_id, paid, earned

    def reserve_list(self, user_id):
        with self.connect() as conn:
            self.access(conn, user_id)
            conn.execute("UPDATE reservations SET status='expired' WHERE status='active' AND expires_at<=CURRENT_TIMESTAMP")
        return self.query('''SELECT r.reservation_id,c.full_name,r.created_at,r.expires_at,
                              CASE WHEN r.status='active' AND r.expires_at<=CURRENT_TIMESTAMP
                                   THEN 'expired' ELSE r.status END,
                              COALESCE(STRING_AGG(v.sku||' ×'||i.quantity,', ' ORDER BY v.sku),''),
                              COALESCE(SUM(i.quantity),0)
                              FROM reservations r JOIN customers c ON c.customer_id=r.customer_id
                              LEFT JOIN reservation_items i ON i.reservation_id=r.reservation_id
                              LEFT JOIN product_variants v ON v.variant_id=i.variant_id
                              GROUP BY r.reservation_id,c.full_name
                              ORDER BY r.reservation_id DESC''', user_id=user_id)

    def reservation_items(self, user_id, reservation_id):
        return self.query('''SELECT i.variant_id,v.sku,i.quantity FROM reservation_items i
                              JOIN product_variants v ON v.variant_id=i.variant_id
                              WHERE i.reservation_id=%s''', (reservation_id,), user_id)

    def save_reservation(self, user_id, customer_id, expiry, lines):
        if not customer_id or not lines:
            raise ValueError('Выберите покупателя и товары')
        if expiry <= datetime.now():
            raise ValueError('Срок резерва должен быть в будущем')
        with self.connect() as conn:
            _, emp_id = self.access(conn, user_id)
            ids = [int(i['variant_id']) for i in lines]
            if len(ids) != len(set(ids)):
                raise ValueError('Товар повторяется в резерве')
            conn.execute('SELECT variant_id FROM product_variants WHERE variant_id=ANY(%s) ORDER BY variant_id FOR UPDATE',
                         (ids,)).fetchall()
            available = dict(conn.execute('SELECT variant_id,available_quantity FROM product_stock WHERE variant_id=ANY(%s)',
                                          (ids,)).fetchall())
            for line in lines:
                vid, q = int(line['variant_id']),quantity(line['quantity'])
                if vid not in available or q > available[vid]:
                    raise ValueError(f'Для выбранного товара доступно только {available.get(vid, 0)} шт.')
            rid = conn.execute('''INSERT INTO reservations(customer_id,employee_id,expires_at,status)
                VALUES (%s,%s,%s,'active') RETURNING reservation_id''',
                (customer_id,emp_id,expiry)).fetchone()[0]
            for line in lines:
                conn.execute('''INSERT INTO reservation_items(reservation_id,variant_id,quantity)
                    VALUES (%s,%s,%s)''', (rid,int(line['variant_id']),quantity(line['quantity'])))
            return rid

    def cancel_reservation(self, user_id, reservation_id):
        with self.connect() as conn:
            self.access(conn, user_id)
            cur = conn.execute('''UPDATE reservations SET status='cancelled'
                WHERE reservation_id=%s AND status='active' AND expires_at>CURRENT_TIMESTAMP''',
                (reservation_id,))
            if not cur.rowcount:
                raise ValueError('Резерв уже недействителен')

    def returns_list(self, user_id):
        return self.query('''SELECT r.return_id,r.returned_at,r.sale_id,e.full_name,
                              COALESCE(SUM(i.refund_amount),0),COALESCE(r.reason,'')
                              FROM returns r JOIN employees e ON e.employee_id=r.employee_id
                              LEFT JOIN return_items i ON i.return_id=r.return_id
                              GROUP BY r.return_id,e.full_name ORDER BY r.return_id DESC''', user_id=user_id)

    def save_return(self, user_id, sale_id, lines, reason='', expected=None):
        if not lines:
            raise ValueError('Выберите товары для возврата')
        with self.connect() as conn:
            _, emp_id = self.access(conn, user_id)
            customer = conn.execute('SELECT customer_id FROM sales WHERE sale_id=%s FOR UPDATE',
                                    (sale_id,)).fetchone()
            if not customer:
                raise ValueError('Продажа не найдена')
            if customer[0]:
                conn.execute('SELECT customer_id FROM customers WHERE customer_id=%s FOR UPDATE', (customer[0],))
            ids = [int(line['sale_item_id']) for line in lines]
            if len(set(ids)) != len(ids):
                raise ValueError('Позиция повторяется в возврате')
            prior = dict(conn.execute('''SELECT si.sale_item_id,
                 COALESCE((SELECT SUM(q.quantity) FROM return_items q WHERE q.sale_item_id=si.sale_item_id),0)
                 FROM sale_items si WHERE si.sale_id=%s FOR UPDATE''', (sale_id,)).fetchall())
            snapshots = {r[0]:r for r in conn.execute('''SELECT sale_item_id,quantity,paid_amount,bonuses_used,bonuses_earned
                FROM sale_items WHERE sale_id=%s''', (sale_id,))}
            prepared = []
            refund_total = Decimal('0.00')
            used_restore = Decimal('0.00')
            earned_reverse = Decimal('0.00')
            for line in lines:
                sid = int(line['sale_item_id'])
                if sid not in snapshots:
                    raise ValueError('Позиция не принадлежит этой продаже')
                q = quantity(line['quantity'])
                prev = prior[sid]
                original = snapshots[sid]
                if prev + q > original[1]:
                    raise ValueError(f'Для позиции {sid} доступно к возврату {original[1]-prev} шт.')
                refund, used, earned = [return_share(amount, prev, q, original[1]) for amount in original[2:5]]
                refund_total += refund
                used_restore += used
                earned_reverse += earned
                prepared.append((sid,q,refund,bool(line.get('restock',True))))
            if expected is not None and (refund_total, used_restore, earned_reverse) != expected:
                raise ValueError('Сумма возврата изменилась. Повторно загрузите товары продажи')
            rid = conn.execute('''INSERT INTO returns(sale_id,employee_id,reason) VALUES (%s,%s,%s)
                RETURNING return_id''', (sale_id,emp_id,reason.strip() or None)).fetchone()[0]
            for sid,q,refund,restock in prepared:
                conn.execute('''INSERT INTO return_items
                    (return_id,sale_id,sale_item_id,quantity,refund_amount,restock)
                    VALUES (%s,%s,%s,%s,%s,%s)''', (rid,sale_id,sid,q,refund,restock))
            if customer[0] and used_restore:
                conn.execute('''INSERT INTO bonus_transactions
                    (customer_id,employee_id,return_id,amount,description)
                    VALUES (%s,%s,%s,%s,%s)''',
                    (customer[0],emp_id,rid,used_restore,'Восстановление бонусов при возврате'))
            if customer[0] and earned_reverse:
                conn.execute('''INSERT INTO bonus_transactions
                    (customer_id,employee_id,return_id,amount,description)
                    VALUES (%s,%s,%s,%s,%s)''',
                    (customer[0],emp_id,rid,-earned_reverse,'Отмена начисленных бонусов при возврате'))
            return rid,refund_total,used_restore,earned_reverse

    def accounts(self, user_id):
        return self.query('''SELECT u.user_id,e.full_name,u.login,r.name,
                              NOT u.is_blocked AND e.is_active,e.phone,u.employee_id
                              FROM users u JOIN employees e ON e.employee_id=u.employee_id
                              JOIN roles r ON r.role_id=u.role_id ORDER BY e.full_name''',
                          user_id=user_id,admin=True)

    def save_account(self, user_id, account_id, name, phone, login, role, password, active, hash_password):
        if not name.strip() or not login.strip() or role not in ('Продавец','Администратор'):
            raise ValueError('Заполните ФИО, логин и роль')
        if account_id == user_id and (not active or role != 'Администратор'):
            raise ValueError('Нельзя отключить или понизить собственную учётную запись')
        if not account_id and not password:
            raise ValueError('Задайте пароль новой учетной записи')
        with self.connect(admin=True) as conn:
            self.access(conn,user_id,True)
            role_id = conn.execute('SELECT role_id FROM roles WHERE name=%s',(role,)).fetchone()
            if not role_id:
                raise ValueError('Роль отсутствует в базе')
            if account_id:
                emp = conn.execute('SELECT employee_id FROM users WHERE user_id=%s',(account_id,)).fetchone()
                if not emp:
                    raise ValueError('Учетная запись не найдена')
                conn.execute('UPDATE employees SET full_name=%s,phone=%s,is_active=%s WHERE employee_id=%s',
                             (name.strip(),(phone or '').strip() or None,active,emp[0]))
                conn.execute('UPDATE users SET login=%s,role_id=%s,is_blocked=%s WHERE user_id=%s',
                             (login.strip(),role_id[0],not active,account_id))
                if password:
                    conn.execute('UPDATE users SET password_hash=%s WHERE user_id=%s',
                                 (hash_password(password),account_id))
            else:
                emp = conn.execute('''INSERT INTO employees(full_name,phone,is_active) VALUES (%s,%s,%s)
                    RETURNING employee_id''',(name.strip(),(phone or '').strip() or None,active)).fetchone()[0]
                conn.execute('''INSERT INTO users(employee_id,role_id,login,password_hash,is_blocked)
                    VALUES (%s,%s,%s,%s,%s)''',(emp,role_id[0],login.strip(),hash_password(password),not active))

    def report(self, user_id, kind, start, finish):
        statements = {
            'Продажи': '''SELECT s.sold_at::date,s.sale_id,COALESCE(c.full_name,'Без покупателя'),
                s.total_amount,s.bonuses_used,s.bonuses_earned FROM sales s
                LEFT JOIN customers c ON c.customer_id=s.customer_id
                WHERE s.sold_at::date BETWEEN %s AND %s ORDER BY s.sold_at DESC''',
            'Возвраты': '''SELECT r.returned_at::date,r.return_id,r.sale_id,
                COALESCE(SUM(ri.refund_amount),0) FROM returns r
                LEFT JOIN return_items ri ON ri.return_id=r.return_id
                WHERE r.returned_at::date BETWEEN %s AND %s
                GROUP BY r.return_id ORDER BY r.return_id DESC''',
            'Выручка': '''SELECT x.operation_at::date,x.operation_type,x.operation_id,x.amount
                FROM revenue_operations x WHERE x.operation_at::date BETWEEN %s AND %s
                ORDER BY x.operation_at DESC''',
            'Остатки': '''SELECT v.sku,p.name,z.name,c.name,st.stock_quantity,
                st.reserved_quantity,st.available_quantity FROM product_stock st
                JOIN product_variants v ON v.variant_id=st.variant_id
                JOIN products p ON p.product_id=v.product_id
                JOIN sizes z ON z.size_id=v.size_id JOIN colors c ON c.color_id=v.color_id
                ORDER BY p.name,v.sku''',
            'Востребованность': '''WITH movements AS (
                SELECT si.variant_id,si.quantity,si.paid_amount AS amount
                FROM sale_items si JOIN sales s ON s.sale_id=si.sale_id
                WHERE s.sold_at::date BETWEEN %s AND %s
                UNION ALL
                SELECT si.variant_id,-ri.quantity,-ri.refund_amount
                FROM return_items ri JOIN returns r ON r.return_id=ri.return_id
                JOIN sale_items si ON si.sale_item_id=ri.sale_item_id
                WHERE r.returned_at::date BETWEEN %s AND %s)
                SELECT p.name,v.sku,z.name,c.name,SUM(m.quantity) AS net_qty,SUM(m.amount)
                FROM movements m JOIN product_variants v ON v.variant_id=m.variant_id
                JOIN products p ON p.product_id=v.product_id
                JOIN sizes z ON z.size_id=v.size_id JOIN colors c ON c.color_id=v.color_id
                GROUP BY v.variant_id,p.name,z.name,c.name
                ORDER BY net_qty DESC,p.name'''
        }
        if start > finish:
            raise ValueError('Дата окончания раньше даты начала')
        if kind not in statements:
            raise ValueError('Неизвестный отчет')
        pars = (start,finish,start,finish) if kind == 'Востребованность' else (() if kind=='Остатки' else (start,finish))
        return self.query(statements[kind],pars,user_id,admin=True)