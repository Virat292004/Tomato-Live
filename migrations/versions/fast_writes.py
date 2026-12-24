"""Execute each API mutation and its durable events in one PostgreSQL call."""
from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.execute("""
    create function order_json(o orders) returns jsonb language sql stable as $$
        select to_jsonb(o) - 'client_key' - 'fingerprint'
    $$;

    create function place_order(uid text, shop text, amount bigint, dest jsonb,
        basket jsonb, k text, digest text) returns jsonb language plpgsql as $$
    declare o orders;
    begin
        if not exists(select 1 from users where id=shop and role='RESTAURANT' and enabled) then
            raise exception 'Unknown restaurant' using detail='404';
        end if;
        insert into orders(customer_id,restaurant_id,total,delivery,items,client_key,fingerprint,storefront)
        select id,shop,amount,dest,basket,k,digest,storefront from users
        where id=uid and enabled and role='CUSTOMER'
        on conflict(customer_id,client_key) do nothing returning * into o;
        if found then
            insert into history(order_id,status,actor,role) values(o.id,'PLACED',uid,'CUSTOMER');
            insert into outbox(order_id,event) values(o.id,'order.placed');
        else
            select * into o from orders where customer_id=uid and client_key=k;
            if not found then raise exception 'Forbidden' using detail='403'; end if;
            if o.fingerprint is distinct from digest then
                raise exception 'Idempotency key reused' using detail='409';
            end if;
        end if;
        return order_json(o);
    end $$;

    create function change_order(oid text,uid text,dest text,note text)
    returns jsonb language plpgsql as $$
    declare o orders; prev text; actor_role text;
    begin
        select * into o from orders where id=oid for update;
        if not found then raise exception 'Unknown order' using detail='404'; end if;
        select role into actor_role from users where id=uid and enabled;
        if not coalesce(
            (actor_role='CUSTOMER' and uid=o.customer_id and dest='CANCELLED') or
            (actor_role='RESTAURANT' and uid=o.restaurant_id and dest in ('ACCEPTED','READY')) or
            (actor_role='RIDER' and uid=o.rider_id and dest in ('PICKED_UP','DELIVERED')),false)
        then raise exception 'Forbidden' using detail='403'; end if;
        prev := o.status;
        if not ((prev='PLACED' and dest='ACCEPTED') or
                (prev='ACCEPTED' and dest='READY') or
                (prev='READY' and dest='PICKED_UP') or
                (prev='PICKED_UP' and dest='DELIVERED') or
                (prev in ('PLACED','ACCEPTED','READY') and dest='CANCELLED'))
        then raise exception 'Invalid order transition' using detail='409'; end if;
        if dest<>'CANCELLED' and o.payment_status<>'PAID' then
            raise exception 'Payment required' using detail='409';
        end if;
        if dest in ('DELIVERED','CANCELLED') then
            update offers set status=case when dest='DELIVERED' then 'COMPLETED' else dest end
            where order_id=oid and status in ('PENDING','ACCEPTED');
        end if;
        update orders set status=dest, updated_at=clock_timestamp(),
            ready_at=case when dest='READY' then clock_timestamp() else ready_at end,
            rider_id=case when dest='CANCELLED' then null else rider_id end
            where id=oid returning * into o;
        insert into history(order_id,previous,status,actor,role,reason)
            values(oid,prev,dest,uid,actor_role,note);
        insert into outbox(order_id,event) values(oid,'order.'||lower(dest));
        return order_json(o);
    end $$;

    create function apply_payment(oid text,eid text,amount bigint,kind text)
    returns jsonb language plpgsql as $$
    declare o orders;
    begin
        select * into o from orders where id=oid for update;
        if not found then raise exception 'Unknown order' using detail='404'; end if;
        if o.total<>amount or o.status='CANCELLED' then
            raise exception 'Payment mismatch or cancelled' using detail='409';
        end if;
        insert into payments(id,order_id,amount,event) values(eid,oid,amount,kind)
        on conflict do nothing;
        if not found then raise exception 'Duplicate payment' using detail='409'; end if;
        if o.payment_status<>'PAID' then
            update orders set payment_status=case when kind='payment.succeeded' then 'PAID' else 'FAILED' end,
                updated_at=clock_timestamp() where id=oid returning * into o;
            insert into outbox(order_id,event) values(oid,kind);
        end if;
        return order_json(o);
    end $$;

    create function take_offer(uid text,fid text) returns jsonb language plpgsql as $$
    declare o orders; f offers;
    begin
        select * into o from orders where id=(
            select order_id from offers where id=fid and rider_id=uid
        ) for update;
        if not found then raise exception 'Unknown offer' using detail='404'; end if;
        select * into f from offers where id=fid for update;
        if f.status='ACCEPTED' and o.rider_id=uid then return order_json(o); end if;
        if o.status<>'READY' or o.rider_id is not null then
            raise exception 'Unavailable order' using detail='409';
        end if;
        update offers set status='ACCEPTED' where id=fid and status='PENDING'
            and expires>clock_timestamp();
        if not found then raise exception 'Invalid or expired offer' using detail='409'; end if;
        update orders set rider_id=uid,assigned_at=clock_timestamp(),updated_at=clock_timestamp()
            where id=o.id returning * into o;
        insert into outbox(order_id,event) values(o.id,'rider.assigned');
        return order_json(o);
    end $$;
    """)


def downgrade():
    op.execute("""
        drop function take_offer(text,text);
        drop function apply_payment(text,text,bigint,text);
        drop function change_order(text,text,text,text);
        drop function place_order(text,text,bigint,jsonb,jsonb,text,text);
        drop function order_json(orders);
    """)
