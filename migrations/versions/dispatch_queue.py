"""Reserve from fresh, distance-ordered candidate lists in the hosted worker."""
from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.execute("""
    create function dispatch_ranked(oid text, candidates text[], tries int, timeout_s int)
    returns void language plpgsql as $$
    declare o orders; chosen record;
    begin
        select * into o from orders where id=oid for update;
        if not found or o.status<>'READY' or o.rider_id is not null or
           exists(select 1 from offers where order_id=oid and status='PENDING')
        then return; end if;
        select u.id,s.slot into chosen
        from unnest(candidates) with ordinality as c(id,pos)
        join users u on u.id=c.id join slots s on s.rider_id=u.id
        where u.enabled and u.storefront=o.storefront
          and not exists(select 1 from offers f where f.rider_id=s.rider_id
              and f.slot=s.slot and f.status in ('PENDING','ACCEPTED'))
          and not exists(select 1 from offers f where f.order_id=oid and f.rider_id=u.id
              and f.status='EXPIRED' and f.expires>now()-interval '60 seconds')
        order by c.pos,s.slot limit 1 for no key update of u skip locked;
        if found then
            insert into offers(order_id,rider_id,slot,expires)
            values(oid,chosen.id,chosen.slot,clock_timestamp()+timeout_s*interval '1 second')
            on conflict do nothing;
            if found then
                insert into outbox(order_id,event) values(oid,'offer.created');
                return;
            end if;
        end if;
        insert into outbox(order_id,event,due,attempt)
        values(oid,'dispatch.retry',clock_timestamp()+
            least(10,power(2,least(tries,4)))*interval '1 second',tries+1);
    end $$;
    """)


def downgrade():
    op.execute("drop function dispatch_ranked(text,text[],int,int)")
